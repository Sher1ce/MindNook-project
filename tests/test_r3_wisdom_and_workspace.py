from types import SimpleNamespace
import pytest
from sqlalchemy import select
from app.models import (
    Subject,
    Course,
    KnowledgePoint,
    Question,
    Quiz,
    KnowledgeEvidence,
    ChatSession,
)
from app.models.wisdom_models import WisdomQuestionSkill, WisdomPolicyLog
from app.services.knowledge.knowledge import link_question
from app.services.knowledge.knowledge_evidence import record_question_evidence
from app.services.wisdom.wisdom_spine import log_action
from app.services.wisdom.wisdom_spine import collect_subskill_evidences


@pytest.fixture
def setup(db_session):
    db = db_session
    s = Subject(name="English R3")
    quiz = Quiz(title="r3")
    db.add_all([s, quiz])
    db.flush()
    p = KnowledgePoint(name="verbs", subject_id=s.id)
    c = Course(title="verbs", subject_id=s.id)
    db.add_all([p, c])
    qs = []
    for i, stem in enumerate(
        [
            "find 1 verb",
            "find 3 verbs",
            "identify tense",
            "find 2 verb",
            "classify noun",
            "match words",
        ]
    ):
        q = Question(
            quiz_id=quiz.id, stem=stem, ordinal=i, type="single_choice", answer="secret"
        )
        db.add(q)
        db.flush()
        link_question(p, q.id)
        qs.append(q)
    db.commit()
    return db, s, p, c, qs


def answer(db, q, ok, source="quiz", **kw):
    record_question_evidence(db, q, source=source, correct=ok, **kw)
    db.commit()
    return db.scalar(
        select(KnowledgeEvidence).order_by(KnowledgeEvidence.created_at.desc())
    )


def test_formal_review_policy(setup, client):
    db, s, p, c, q = setup
    first = answer(db, q[0], False)
    skill = first.detail["direct_subskill_id"]
    assert db.get(WisdomQuestionSkill, (q[0].id, skill)).attribution == "direct"
    assert not answer(db, q[3], True, "review").detail["promotion_eligible"]
    assert not answer(db, q[0], True, "review").detail["promotion_eligible"]
    assert not answer(db, q[1], True, "review", used_hint=True).independent
    assert not answer(db, q[4], True, "review", self_reported_guess=True).independent
    session = ChatSession()
    db.add(session)
    db.flush()
    log_action(
        db,
        session,
        SimpleNamespace(
            wisdom_active=True,
            target_subskill_id=skill,
            decision=SimpleNamespace(action="DIRECT_EXPLAIN"),
        ),
    )
    db.commit()
    assert answer(db, q[2], True, "review").detail["promotion_eligible"]
    assert p.understanding_status == "能独立做"
    log = db.scalar(select(WisdomPolicyLog))
    assert log.intervention_id and log.next_unprompted_new_family_pass
    assert (
        len({e.family_id for e in collect_subskill_evidences(db, p.user_id, skill)})
        == 2
    )
    report = client.get("/api/wisdom/report")
    assert "secret" not in report.text
    assert {"false_mastery_rejected", "mastery_promoted", "hypothesis_created"} <= {
        e["kind"] for e in report.json()["timeline"]
    }


def test_sync(setup, client):
    db, s, p, c, q = setup
    answer(db, q[0], True)
    answer(db, q[1], False)
    assert client.get("/api/wisdom/report").json()["summary"]["disputed_count"] == 1
    answer(db, q[2], False)
    assert p.understanding_status == "能跟做"
    root = "/api/subjects/" + s.id
    for path in [
        root + "/workspace",
        "/api/home?subject_id=" + s.id,
        "/api/courses/" + c.id,
        "/api/wisdom/report",
    ]:
        res = client.get(path)
        assert res.status_code == 200, res.text
        active = res.json()["active_weaknesses"]
        assert active[0]["id"] == p.id and active[0]["state"] == "active"
    assert (
        client.put(root + "/stage", json={"stage": "CET-6"}).json()["current_stage"]
        == "CET-6"
    )
    blocks = [dict(key="materials", label="资料", enabled=False, order=1)]
    assert client.put(root + "/layout", json=dict(blocks=blocks)).status_code == 200
    assert client.get(root + "/workspace").json()["layout_blocks"] == blocks


def test_adjustments(setup, client):
    db, s, p, c, q = setup
    answer(db, q[0], False)
    answer(db, q[1], False)

    def facts():
        return db.execute(select(KnowledgeEvidence.__table__)).all()

    before = facts()
    url = "/api/profile/adjustments"
    for action, value in [("lock", 4), ("prefer", 2)]:
        out = client.post(
            url, json=dict(action=action, field="difficulty_level", value=value)
        ).json()
        assert out["effective_profile"]["difficulty_level"] == 4
        if action == "lock":
            lock = out["adjustment"]["id"]
    out = client.post(url + "/" + lock + "/undo").json()
    assert out["effective_profile"]["difficulty_level"] == 2
    hidden = client.post(
        url, json=dict(action="suppress", field="weakness_tag", value=p.id)
    ).json()
    assert not client.get("/api/wisdom/report").json()["active_weaknesses"]
    client.post(url + "/" + hidden["adjustment"]["id"] + "/undo")
    assert client.get("/api/wisdom/report").json()["active_weaknesses"]
    assert client.get(url).json()["effective_profile"]["revision"] == 5
    assert facts() == before


def test_ai_undo_and_priority(setup, client):
    db, s, p, c, q = setup
    for question in q[:5]:
        answer(db, question, False)
    url = "/api/profile/adjustments"
    state = client.get(url, params={"scope": "subject", "scope_id": s.id}).json()[
        "effective_profile"
    ]
    assert state["difficulty_level"] == 2
    ai = state["recent_ai_adjustments"][0]
    assert client.get(url).json()["effective_profile"]["difficulty_level"] == 3
    assert (
        client.post(url + "/" + ai["id"] + "/undo").json()["effective_profile"][
            "difficulty_level"
        ]
        == 3
    )
    assert client.post(url + "/" + ai["id"] + "/undo").status_code == 409


def test_alias_layout_and_stage(setup, client):
    db, s, p, c, q = setup
    root = "/api/subjects/" + s.id
    assert (
        client.put(root + "/stage", json={"stage": "cet6"}).json()["current_stage"]
        == "CET-6"
    )
    layout = [dict(key="materials", title="资料", enabled=True, order=0)]
    assert (
        client.put(root + "/layout", json=dict(layout=layout)).json()["layout_blocks"][
            0
        ]["label"]
        == "资料"
    )


def test_generated_link_and_no_model(client, db_session, document, monkeypatch):
    from app.models import Document
    from app.services.knowledge.knowledge import link_document
    from app import llm

    db = db_session
    doc = db.get(Document, document["id"])
    s = Subject(name="Physics R3")
    db.add(s)
    db.flush()
    doc.subject_id = s.id
    point = KnowledgePoint(name="应力集中", subject_id=s.id)
    db.add(point)
    db.flush()
    link_document(point, doc.id)
    db.commit()
    result = client.post(
        "/api/quizzes/generate",
        json={
            "document_ids": [doc.id],
            "count": 2,
            "types": ["single_choice", "true_false"],
        },
    )
    assert result.status_code == 200, result.text
    quiz = result.json()
    qs = list(db.scalars(select(Question).where(Question.quiz_id == quiz["id"])))
    assert qs and all(
        db.scalar(
            select(WisdomQuestionSkill).where(WisdomQuestionSkill.question_id == q.id)
        )
        for q in qs
    )

    def blocked(*args, **kw):
        pytest.fail("unexpected LLM call")

    monkeypatch.setattr(llm, "get_llm", blocked)
    result = client.post(
        "/api/quizzes/" + quiz["id"] + "/submit",
        json={"answers": [dict(question_id=q.id, answer=q.answer) for q in qs]},
    )
    assert result.status_code == 200, result.text
    assert client.get("/api/wisdom/report").json()["summary"]["total_evidence"] >= len(
        qs
    )
