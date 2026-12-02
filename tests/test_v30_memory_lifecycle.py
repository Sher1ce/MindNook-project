from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models.memory_models import LearnerMemory
from app.models import KnowledgePoint, KnowledgePointQuestion, Question, Quiz, Subject, now
from app.schemas.agent_actions import RememberMemoryArgs
from app.services.agent import agent_actions, workspace
from app.services.wisdom import wisdom_observations, wisdom_router, wisdom_spine
from app.services.knowledge.knowledge_evidence import add_evidence, recompute_understanding, record_question_evidence
from app.services.knowledge.memory_lifecycle import add_or_reuse_memory
from app.models.wisdom_models import WisdomNode, WisdomQuestionSkill, WisdomSubskill


def _subject(db):
    subject = Subject(user_id="local", name="线性代数")
    db.add(subject)
    db.flush()
    return subject


def _point(db, subject):
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="矩阵秩")
    db.add(point)
    db.flush()
    return point


def _node(db, subject):
    node = WisdomNode(user_id="local", subject_id=subject.id, node_key="rank", title="矩阵秩")
    db.add(node)
    db.flush()
    return node


def _question(db, point, stem):
    quiz = Quiz(user_id="local", title=stem)
    db.add(quiz)
    db.flush()
    question = Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="single_choice", stem=stem,
                        answer="A", options=[{"key": "A", "text": "正确"}, {"key": "B", "text": "错误"}])
    db.add(question)
    db.flush()
    db.add(KnowledgePointQuestion(question_id=question.id, knowledge_point_id=point.id))
    db.flush()
    return question


def test_core_preferences_reuse_and_supersede_within_scope(client, db_session):
    subject = _subject(db_session)
    db_session.commit()

    def remember(title, summary, subject_id=None, user_id="local"):
        args = RememberMemoryArgs(title=title, summary=summary, subject_id=subject_id)
        return agent_actions.remember_learner_memory(db_session, user_id, args).data["memory_id"]

    old_id = remember("讲解节奏偏好", "慢一点")
    assert remember("讲解节奏偏好", "每讲一步都停一下") == old_id
    scoped_id = remember("讲解节奏偏好", "慢一点", subject_id=subject.id)
    other_user_id = remember("讲解节奏偏好", "慢一点", user_id="other")
    depth_id = remember("讲解深度偏好", "给完整推导")
    response = client.post("/api/memories", json={
        "tier": "core", "title": "教学速度偏好", "summary": "加快讲解",
    })
    assert response.status_code == 200, response.text
    current_id = response.json()["id"]
    assert current_id != old_id
    md_text = workspace.read_file("记忆档案/长期学习记忆.md")
    assert "加快讲解" in md_text
    assert "每讲一步都停一下" not in md_text
    assert remember("授课节奏偏好", "加快讲解。") == current_id
    assert remember("教学速度偏好", "现在可以讲快些") == current_id
    db_session.expire_all()
    assert db_session.get(LearnerMemory, old_id).status == "superseded"
    assert all(db_session.get(LearnerMemory, mid).status == "active"
               for mid in (scoped_id, other_user_id, depth_id, current_id))

    response = client.patch(f"/api/memories/{old_id}", json={"status": "active", "summary": "放慢讲解"})
    assert response.status_code == 200, response.text
    db_session.expire_all()
    assert db_session.get(LearnerMemory, current_id).status == "superseded"


def test_concurrent_first_core_memory_creation_reuses_one_row(db_session):
    contender_started = Event()
    engine = db_session.get_bind()

    def remember(session, summary):
        return add_or_reuse_memory(session, LearnerMemory(
            user_id="local", tier="core", status="active", title="学习偏好", summary=summary,
        ), set()).id

    def second_writer():
        with Session(engine) as session:
            @event.listens_for(session.connection(), "before_cursor_execute")
            def signal_write(_conn, _cursor, statement, _params, _context, _many):
                if statement == "BEGIN IMMEDIATE" or statement.startswith("INSERT INTO learner_memories"):
                    contender_started.set()

            memory_id = remember(session, "第二次确认")
            session.commit()
            return memory_id

    with ThreadPoolExecutor(max_workers=1) as pool:
        first_id = remember(db_session, "第一次确认")
        contender = pool.submit(second_writer)
        try:
            assert contender_started.wait(timeout=5)
            db_session.commit()
        finally:
            db_session.rollback()
        assert contender.result(timeout=5) == first_id

    rows = db_session.scalars(select(LearnerMemory)).all()
    assert [(row.id, row.summary) for row in rows] == [(first_id, "第二次确认")]


def test_point_mastery_requires_a_later_formal_success(db_session, monkeypatch):
    subject = _subject(db_session)
    point = _point(db_session, subject)
    stamp = now() - timedelta(hours=2)
    for offset in (4, 2):
        add_evidence(db_session, point, source="quiz", dedupe_key=f"old:{offset}", correct=True,
                     independent=True, created_at=stamp - timedelta(days=offset))
    monkeypatch.setattr(wisdom_observations, "now", lambda: stamp)
    incident = {"subject_id": subject.id, "knowledge_point_id": point.id, "title": "漏算行变换",
                "summary": "遗漏第三行", "origin_key": "incident:point"}
    memory = wisdom_observations.record_urgent_diagnostic_memory(db_session, "local", **incident)
    original_ttl = memory.urgent_until
    assert recompute_understanding(db_session, point)["understanding_status"] == "熟练稳定"
    assert memory.status == "active"
    for key, source, assisted in (("self-rating", "self", False), ("hint", "quiz", True)):
        add_evidence(db_session, point, source=source, dedupe_key=key, correct=True,
                     independent=True, used_hint=assisted, created_at=stamp + timedelta(minutes=1))
    recompute_understanding(db_session, point, backfill=False)
    assert (memory.status, memory.urgent_until) == ("active", original_ttl)
    add_evidence(db_session, point, source="photo", dedupe_key="fresh", correct=True, independent=True,
                 created_at=stamp + timedelta(minutes=2))
    assert recompute_understanding(db_session, point, backfill=False)["understanding_status"] == "熟练稳定"
    assert (memory.status, memory.urgency, memory.urgent_until) == ("resolved", "normal", None)
    replay = wisdom_observations.record_urgent_diagnostic_memory(db_session, "local", **incident)
    assert (replay.id, replay.status, replay.urgent_until) == (memory.id, "resolved", None)


def test_real_quiz_resolves_subskill_only_memory_and_reuses_row_on_recurrence(client, db_session):
    subject = _subject(db_session)
    point = _point(db_session, subject)
    node = _node(db_session, subject)
    skill = WisdomSubskill(user_id="local", subject_id=subject.id, operation="measure",
                           canonical_key="rank", title="计算秩")
    db_session.add(skill)
    db_session.flush()
    first = _question(db_session, point, "行阶梯形判断")
    second = _question(db_session, point, "矩阵消元判断")
    for question in (first, second):
        db_session.add(WisdomQuestionSkill(question_id=question.id, sub_skill_id=skill.id, node_id=node.id))
    db_session.flush()
    record_question_evidence(db_session, first, source="quiz", correct=True, dedupe_key="earlier",
                             created_at=now() - timedelta(days=2))
    db_session.commit()

    def submit(question, answer, **context):
        response = client.post(f"/api/quizzes/{question.quiz_id}/submit", json={
            "answers": [{"question_id": question.id, "answer": answer, **context}],
        })
        assert response.status_code == 200, response.text
        db_session.expire_all()
        return response.json()["attempt_id"]

    miss_id = submit(first, "B")
    memory = db_session.scalars(select(LearnerMemory).where(LearnerMemory.sub_skill_id == skill.id)).one()
    assert (memory.knowledge_point_id, memory.status, memory.urgency) == (None, "active", "urgent")
    ttl = memory.urgent_until
    wisdom_observations.emit_domain_signal(
        db_session, "local", origin_kind="quiz", origin_key=f"quiz:{miss_id}:{first.id}",
        focus_key=f"q:{first.id}", correct=False, urgent_title=memory.title,
    )
    db_session.commit()
    assert (memory.urgent_until, memory.occurrence_count) == (ttl, 1)

    submit(second, "A", used_hint=True)
    assert memory.status == "active"
    submit(second, "A")
    assert (memory.status, memory.urgency, memory.urgent_until) == ("resolved", "normal", None)

    submit(second, "B")
    assert (memory.status, memory.urgency, memory.occurrence_count) == ("active", "urgent", 2)
    assert second.stem in memory.title and memory.urgent_until > ttl
    assert db_session.scalars(select(LearnerMemory.id).where(LearnerMemory.sub_skill_id == skill.id)).all() == [memory.id]


def test_ttl_boundary_matches_brief_overview_and_global_count(client, db_session, monkeypatch):
    subject = _subject(db_session)
    node = _node(db_session, subject)
    stamp = now()
    for title, until in (("已过期错因", stamp - timedelta(seconds=1)), ("刚到期错因", stamp),
                         ("未到期错因", stamp + timedelta(seconds=1)), ("长期急诊错因", None)):
        db_session.add(LearnerMemory(
            user_id="local", subject_id=subject.id, wisdom_node_id=node.id, tier="chapter",
            memory_kind="failure_mode", status="active", urgency="urgent", urgent_until=until,
            title=title, summary=title,
        ))
    db_session.commit()
    monkeypatch.setattr(wisdom_router, "now", lambda: stamp)
    monkeypatch.setattr(wisdom_spine, "now", lambda: stamp)

    route = wisdom_router.route_wisdom(db_session, "local", "复习矩阵秩", subject_id=subject.id,
                                       allow_answer_reveal=True)
    summary = {item["label"]: (item["status"], item["priority_queue"]) for item in route.brief.payload["learner_summary"]}
    assert summary["已过期错因"] == summary["刚到期错因"] == ("unobserved", "exploration")
    assert summary["未到期错因"] == summary["长期急诊错因"] == ("fragile", "repair")
    response = client.get("/api/wisdom/overview", params={"subject_id": subject.id})
    assert response.status_code == 200, response.text
    overview = response.json()
    urgencies = {memory["title"]: memory["urgency"] for memory in overview["nodes"][0]["memories"]}
    assert urgencies["已过期错因"] == urgencies["刚到期错因"] == "normal"
    assert urgencies["未到期错因"] == urgencies["长期急诊错因"] == "urgent"
    assert overview["urgent_count"] == 2
