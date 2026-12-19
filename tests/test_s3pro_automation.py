from datetime import timedelta
from types import SimpleNamespace
from sqlalchemy import select, inspect
from app.models import (
    ChatMessage,
    ChatSession,
    KnowledgePoint,
    Subject,
    Document,
    Chunk,
    LearnerProfile,
)
from app.models.base import now
from app.models.domain_automation import migrate, TeachingSuggestion, RetestTask
from app.services import automation as a
from app.services.platform.auth_context import current_user_id


def setup_chat(db):
    subject = Subject(name="数学")
    db.add(subject)
    db.flush()
    chat = ChatSession(subject_id=subject.id)
    p = KnowledgePoint(subject_id=subject.id, name="导数")
    db.add_all([chat, p])
    db.flush()
    return chat, p


def turn(db, chat, i):
    user = ChatMessage(session_id=chat.id, role="user", content=f"导数第{i}步为什么")
    db.add_all(
        [user, ChatMessage(session_id=chat.id, role="assistant", content="请看定义")]
    )
    db.flush()
    return a.observe(db, chat, user)


def test_migration(db_session):
    for _ in range(2):
        migrate(db_session.get_bind())
    for table in ("courses", "course_spec_drafts"):
        assert "duration_minutes" in {
            c["name"] for c in inspect(db_session.get_bind()).get_columns(table)
        }


def test_micro(db_session, client):
    db = db_session
    chat, p = setup_chat(db)
    assert not turn(db, chat, 0)
    assert not turn(db, chat, 1)
    row = turn(db, chat, 2)
    assert row.kind == "micro_course"
    assert not turn(db, chat, 3)
    db.commit()
    url = "/api/teaching-suggestions/" + row.id + "/accept"
    response = client.post(url)
    assert response.status_code == 200, response.text
    assert response.json()["draft_id"] == client.post(url).json()["draft_id"]
    path = "/api/courses/spec-drafts/" + response.json()["draft_id"]
    spec = client.get(path).json()["course_spec"]
    assert spec["duration_minutes"] == 15 and spec["target_lessons"] == 1
    course = client.post(
        path + "/confirm", json={"expected_version": 1, "mode": "defaults"}
    )
    assert course.status_code == 200, course.text
    assert len(course.json()["lessons"]) == 1
    assert course.json()["lessons"][0]["estimated_minutes"] == 15


def test_cooldown(db_session, client):
    db = db_session
    chat, p = setup_chat(db)
    row = [turn(db, chat, i) for i in range(3)][-1]
    db.commit()
    assert (
        client.post("/api/teaching-suggestions/" + row.id + "/dismiss").status_code
        == 200
    )
    db.refresh(row)
    row.created_at = now() - timedelta(days=2)
    other = ChatSession(subject_id=p.subject_id)
    db.add(other)
    db.flush()
    assert not any(turn(db, other, i) for i in range(3))


def test_chapter(db_session):
    db = db_session
    doc = Document(title="微积分", status="ready", source_type="text")
    db.add(doc)
    db.flush()
    for i in range(2):
        db.add(
            Chunk(
                document_id=doc.id, heading=str(i), ordinal=i, text="定义与例题" * 100
            )
        )
    db.flush()
    assert a.chapter(db, doc).kind == "chapter_course"
    assert not a.chapter(db, doc)


def test_policy(db_session, client):
    db = db_session
    chat, p = setup_chat(db)
    row = db.get(LearnerProfile, current_user_id()) or LearnerProfile(
        user_id=current_user_id()
    )
    db.add(row)
    for offset, expected in [(-1, "normal"), (0, "exam"), (7, "exam"), (8, "normal")]:
        row.exam_date = (now() + timedelta(hours=8, days=offset)).date().isoformat()
        assert a.policy(db, p.subject_id)["effective_mode"] == expected
    db.commit()
    assert (
        client.put(
            "/api/today-intent",
            json={"ranking_mode": "normal", "subject_id": p.subject_id},
        ).status_code
        == 200
    )
    assert "automation" in client.get("/api/home").json()


def test_retest(db_session):
    db = db_session
    chat, p = setup_chat(db)
    q = SimpleNamespace(id="original")

    def grade(q, correct, independent=True):
        a.track(
            db,
            p,
            q,
            "quiz",
            correct,
            independent,
            {},
            verified=t if q.id == "new" else None,
        )
        db.flush()

    grade(q, False)
    t = db.scalar(select(RetestTask))
    grade(q, True, False)
    assert t.due_at is None
    grade(q, True)
    assert t.due_at > now() + timedelta(hours=23)
    t.due_at = now() - timedelta(seconds=1)
    grade(q, True)
    assert t.status == "scheduled"
    for independent in [False, True]:
        t.status = "started"
        t.variant_id = "new"
        db.flush()
        grade(SimpleNamespace(id="new"), True, independent)
        assert t.status == ("passed" if independent else "scheduled")


def test_archive_short_and_isolation(db_session, client):
    db = db_session
    chat, p = setup_chat(db)
    foreign = TeachingSuggestion(
        user_id="another", kind="chapter_course", title="private"
    )
    db.add(foreign)
    db.commit()
    response = client.post(f"/api/chat/sessions/{chat.id}/archive-note")
    assert response.status_code == 202 and response.json()["queued"] is False
    assert (
        client.post(f"/api/teaching-suggestions/{foreign.id}/accept").status_code == 404
    )
    assert not client.get("/api/teaching-suggestions").json()["items"]


def test_archive_sources(db_session, client, monkeypatch):
    import json
    from app.services import archive_note
    from app.services.knowledge.notes_agent import skeleton
    from app.services.materials.learning_index import search

    db = db_session
    chat, p = setup_chat(db)
    for i in range(6):
        turn(db, chat, i)
    db.commit()
    key = a.learning(db, chat)[0][0].id
    note = skeleton({"sources": [dict(source=key, locator="chat")]}).model_dump()
    note["summary"] = "导数计算方法"
    refs = [["forged"]] * 3

    def generate(*args, **kwargs):
        return json.dumps(dict(note=note, source_message_ids=refs))

    monkeypatch.setattr(
        archive_note, "get_fast_llm", lambda: SimpleNamespace(chat_once=generate)
    )
    url = f"/api/chat/sessions/{chat.id}/archive-note"
    assert client.post(url).json()["skip_reason"] == "generation_failed"
    refs[:] = [[key]] * 3
    result = client.post(url).json()
    assert result.get("note_id"), result
    page = client.get("/api/notes?origin=ai_draft").json()
    assert page["pending_auto_draft_count"] == 1
    assert client.get("/api/notes", params={"q": "导数计算"}).json()["total"] == 1
    assert page["items"][0]["source_session_id"] == chat.id
    assert not search(db, chat.user_id, "导数计算")
    assert (
        search(db, chat.user_id, "导数计算", include_drafts=True)[0].source_type
        == "ai_draft"
    )


def test_retest_submission(db_session, client):
    from app.models import Quiz, Question, KnowledgePointQuestion
    from app.services.knowledge.knowledge_evidence import record_question_evidence

    db = db_session
    chat, p = setup_chat(db)
    questions = []
    for i in [1, 2]:
        quiz = Quiz(title="判断")
        db.add(quiz)
        db.flush()
        q = Question(
            quiz_id=quiz.id,
            ordinal=1,
            type="true_false",
            stem=f"{i}是正数",
            answer="true",
        )
        db.add(q)
        db.flush()
        db.add(KnowledgePointQuestion(question_id=q.id, knowledge_point_id=p.id))
        questions.append(q)
    db.flush()
    record_question_evidence(db, questions[0], source="quiz", correct=False)
    task = db.scalar(select(RetestTask))
    a.correction(
        db,
        SimpleNamespace(
            user_id=p.user_id,
            question_id=questions[0].id,
            corrected_at=now() - timedelta(hours=25),
        ),
    )
    db.commit()
    result = client.post(f"/api/retests/{task.id}/start")
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["question_id"] == questions[1].id and "answer" not in payload
    reply = client.post(
        "/api/review/items/" + payload["review_item_id"] + "/attempt",
        json={"answer": "true"},
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["mastery_transition"]["task_id"] == task.id
    db.refresh(task)
    assert task.status == "passed"


def test_events_cursor(db_session, client):
    db = db_session
    chat, p = setup_chat(db)
    for i in range(3):
        turn(db, chat, i)
    db.commit()
    url = "/api/automation/events"
    frame = client.get(url).text
    assert "micro_course" in frame
    cursor = frame.splitlines()[0].split(": ")[1]
    assert "micro_course" not in client.get(url, headers={"Last-Event-ID": cursor}).text
    assert "micro_course" not in client.get(url, params={"after": cursor}).text


def test_duplicate_help_and_daily_limit(db_session):
    db = db_session
    chat, p = setup_chat(db)
    assert not any(turn(db, chat, 0) for _ in range(4))
    assert not turn(db, chat, 1)
    assert turn(db, chat, 2)
    other = ChatSession(subject_id=p.subject_id)
    db.add(other)
    db.flush()
    assert not any(turn(db, other, i) for i in range(3))
