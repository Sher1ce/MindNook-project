"""P1 作答守卫回归：按入口限定 + 近期窗口 + 陈旧会话 abandoned 清理。"""

import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException

from app import db as app_db
from app.config import ROOT_DIR
from app.models import LectureBlock, Quiz, TeachingSession, now
from app.services.agent import assistant_context
from test_assistant_context import assistant_data  # noqa: F401
from test_assistant_ask import Model  # noqa: F401

SCRIPT = ROOT_DIR / "scripts" / "close_stale_sessions.py"


def load_script():
    spec = importlib.util.spec_from_file_location("close_stale_sessions", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def add_session(db, *, hours_old=0, status="running", order_index=0):
    block = LectureBlock(course_id="as-course", lesson_id="as-lesson",
                         order_index=order_index, title=f"块{order_index}")
    db.add(block)
    db.flush()
    session = TeachingSession(subject_id="as-sub", block_id=block.id,
                              status=status, goal="goal", rubric={})
    db.add(session)
    db.flush()
    session.updated_at = now() - timedelta(hours=hours_old)
    db.commit()
    return session


def add_quiz(db, *, hours_old=0):
    quiz = Quiz(title="近期未作答题组")
    db.add(quiz)
    db.flush()
    quiz.created_at = now() - timedelta(hours=hours_old)
    db.commit()
    return quiz


@pytest.mark.parametrize("surface", ["home", "document", "notes"])
def test_non_assessment_surfaces_ignore_recent_assessment(assistant_data, surface):
    db = assistant_data["db"]
    add_session(db, hours_old=0)
    add_quiz(db, hours_old=0)
    assistant_context.guard_assessment(db, "local", surface)  # 不抛 409


@pytest.mark.parametrize("surface", ["course", "review"])
def test_course_and_review_block_recent_session(assistant_data, surface):
    db = assistant_data["db"]
    add_session(db, hours_old=0)
    with pytest.raises(HTTPException) as exc:
        assistant_context.guard_assessment(db, "local", surface)
    assert exc.value.status_code == 409


@pytest.mark.parametrize("surface", ["course", "review"])
def test_course_and_review_block_recent_unanswered_quiz(assistant_data, surface):
    db = assistant_data["db"]
    add_quiz(db, hours_old=0)
    with pytest.raises(HTTPException) as exc:
        assistant_context.guard_assessment(db, "local", surface)
    assert exc.value.status_code == 409
    assistant_context.guard_assessment(db, "local", "home")


def test_stale_session_is_auto_closed_as_abandoned(assistant_data):
    db = assistant_data["db"]
    session = add_session(db, hours_old=25, status="paused")
    assistant_context.guard_assessment(db, "local", "course")  # 不拦
    db.expire_all()
    stored = db.get(TeachingSession, session.id)
    assert stored.status == "done"
    assert stored.rubric["abandoned"] is True
    assert stored.rubric["abandoned_reason"] == "stale_24h"
    assert stored.rubric["abandoned_at"]
    # 幂等：再次清理/守卫不重复处理也不再拦。
    second = assistant_context.close_stale_in_session(db, user_id="local")
    assert second["scanned"] == 0 and second["closed"] == 0
    assistant_context.guard_assessment(db, "local", "course")


def test_running_session_older_than_active_window_not_blocking(assistant_data):
    db = assistant_data["db"]
    session = add_session(db, hours_old=3, status="running")
    assistant_context.guard_assessment(db, "local", "course")
    db.expire_all()
    assert db.get(TeachingSession, session.id).status == "running"  # 未到 24h 不关闭


def test_old_unanswered_quiz_does_not_block(assistant_data):
    db = assistant_data["db"]
    add_quiz(db, hours_old=3)
    assistant_context.guard_assessment(db, "local", "course")
    assistant_context.guard_assessment(db, "local", "review")


def test_cleanup_script_dry_run_does_not_write_and_apply_is_idempotent(
        assistant_data, capsys):
    db = assistant_data["db"]
    session = add_session(db, hours_old=30, status="interrupted")
    module = load_script()
    url = "sqlite:///" + Path(app_db.engine.url.database).as_posix()

    assert module.main(["--database-url", url, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["dry_run"] is True and report["scanned"] >= 1
    assert report["closed"] == 0
    db.expire_all()
    assert db.get(TeachingSession, session.id).status == "interrupted"

    assert module.main(["--database-url", url, "--apply", "--json"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["closed"] >= 1
    db.expire_all()
    stored = db.get(TeachingSession, session.id)
    assert stored.status == "done" and stored.rubric["abandoned"] is True

    assert module.main(["--database-url", url, "--apply", "--json"]) == 0
    again = json.loads(capsys.readouterr().out)
    assert again["closed"] == 0


def test_home_ask_not_blocked_while_course_ask_is(client, assistant_data, monkeypatch):
    from app.services.agent import assistant_ask

    model = Model()
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    db = assistant_data["db"]
    add_session(db, hours_old=0)
    response = client.post("/api/ai/assistant/ask", json={
        "surface": "home", "anchors": {}, "question": "今天学什么？"})
    assert response.status_code == 200, response.text
    blocked = client.post("/api/ai/assistant/ask", json={
        "surface": "course", "anchors": {"lesson_id": "as-lesson",
                                         "point_id": "as-point"},
        "question": "这个知识点怎么理解？"})
    assert blocked.status_code == 409
