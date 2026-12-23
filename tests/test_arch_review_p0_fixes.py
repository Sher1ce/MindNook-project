"""Regression tests for 2026-12-23 architecture review fixes (P0-01, P0-02, P1-02 & model fallback boundary)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.llm import LLMError
from app.models import (
    ChatDrill,
    ChatSession,
    KnowledgeEvidence,
    KnowledgePoint,
    LearningEvent,
    MistakeState,
    Question,
    Quiz,
    Subject,
    now,
)
from app.models.memory_models import LearnerMemory
from app.models.wisdom_models import WisdomMicroCheck, WisdomNode
from app.routers.agent import chat as router_chat
from app.services.agent import agent_actions, research
from app.services.knowledge.knowledge import link_question
from app.services.knowledge.knowledge_evidence import (
    _independence,
    add_evidence,
    backfill_point,
    recompute_all,
    recompute_understanding,
)
from app.services.wisdom import wisdom_router, wisdom_spine
from app.services.wisdom.wisdom_policy import PolicyDecision


def _make_quiz_question(db: Session, *, stem: str = "求极限 lim_{x->0} sin(2x)/x", answer: str = "B"):
    subj = Subject(user_id="local", name="高等数学")
    quiz = Quiz(user_id="local", title="架构审查回归测验")
    db.add_all([subj, quiz])
    db.flush()
    point = KnowledgePoint(user_id="local", subject_id=subj.id, name="重要极限")
    db.add(point)
    db.flush()
    question = Question(
        user_id="local",
        quiz_id=quiz.id,
        ordinal=1,
        type="single_choice",
        stem=stem,
        options=[
            {"key": "A", "text": "1"},
            {"key": "B", "text": "2"},
            {"key": "C", "text": "0"},
            {"key": "D", "text": "不存在"},
        ],
        answer=answer,
        explanation="2cos(2x) -> 2",
    )
    db.add(question)
    db.flush()
    link_question(point, question.id)
    db.commit()
    return subj, quiz, point, question


# ---------------------------------------------------------------------------
# P0-01: guessed / eliminated consistency across realtime, backfill, recompute
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("confidence", ["guessed", "eliminated"])
def test_p0_01_guess_never_independent_or_promotable_across_all_three_paths(client, db_session, confidence):
    _, quiz, point, question = _make_quiz_question(db_session)

    # 1. Realtime submission
    res = client.post(
        f"/api/quizzes/{quiz.id}/submit",
        json={
            "answers": [
                {
                    "question_id": question.id,
                    "answer": "B",
                    "used_hint": False,
                    "used_answer": False,
                    "confidence_level": confidence,
                }
            ]
        },
    )
    assert res.status_code == 200, res.text
    attempt_id = res.json()["attempt_id"]

    db_session.expire_all()
    realtime_ev = db_session.scalar(
        select(KnowledgeEvidence).where(KnowledgeEvidence.dedupe_key == f"quiz:{attempt_id}:{question.id}")
    )
    assert realtime_ev is not None
    assert realtime_ev.correct is True
    assert realtime_ev.independent is False
    assert realtime_ev.detail.get("promotion_eligible") is False
    point = db_session.get(KnowledgePoint, point.id)
    assert point.understanding_status == "能跟做"

    # 2. Historical backfill (simulate missing KnowledgeEvidence reconstructed from QuizAttempt)
    db_session.delete(realtime_ev)
    point.understanding_status = "没接触过"
    db_session.commit()

    backfill_point(db_session, point)
    recomputed = recompute_understanding(db_session, point, backfill=False)
    db_session.commit()

    backfilled_ev = db_session.scalar(
        select(KnowledgeEvidence).where(KnowledgeEvidence.dedupe_key == f"quiz:{attempt_id}:{question.id}")
    )
    assert backfilled_ev is not None
    assert backfilled_ev.correct is True
    assert backfilled_ev.independent is False
    assert backfilled_ev.detail.get("promotion_eligible") is False
    assert recomputed["independent_correct_count"] == 0
    assert recomputed["understanding_status"] == "能跟做"

    # 3. Repeated recompute (including repairing a stale legacy/buggy row with independent=True)
    backfilled_ev.independent = True
    backfilled_ev.detail = {
        "origin_table": "quiz_attempts",
        "origin_id": attempt_id,
        "grading": {"question_id": question.id, "correct": True, "confidence_level": confidence},
        "promotion_eligible": True,
    }
    point.understanding_status = "能独立做"
    db_session.commit()

    summary = recompute_all(db_session, "local")
    db_session.commit()
    db_session.refresh(backfilled_ev)
    db_session.refresh(point)
    assert backfilled_ev.independent is False
    assert backfilled_ev.detail.get("promotion_eligible") is False
    assert point.understanding_status == "能跟做"
    assert summary["results"][0]["independent_correct_count"] == 0

    # Idempotent repeat recompute produces identical output
    again = recompute_all(db_session, "local")
    assert again["results"] == summary["results"]
    assert again["inserted_evidence"] == 0


def test_p0_01_independence_and_enrich_read_top_level_and_nested_grading(db_session):
    _, _, point, question = _make_quiz_question(db_session)

    for payload in (
        {"used_hint": False, "used_answer": False, "confidence_level": "guessed"},
        {"used_hint": False, "used_answer": False, "confidence_level": "eliminated"},
        {"independent": True, "grading": {"confidence_level": "guessed"}},
        {"independent": True, "grading": {"confidence_level": "eliminated"}},
        {"used_hint": False, "used_answer": False, "grading": {"self_reported_guess": True}},
        {"used_hint": False, "used_answer": False, "self_reported_guess": "guess"},
    ):
        assert _independence(payload) is False
        enriched = wisdom_spine.enrich(db_session, point, question, "quiz", True, payload)
        assert enriched["promotion_eligible"] is False

    solid = {"used_hint": False, "used_answer": False, "confidence_level": "solid"}
    assert _independence(solid) is True
    enriched_solid = wisdom_spine.enrich(db_session, point, question, "quiz", True, solid)
    assert enriched_solid["promotion_eligible"] is True

    # Unknown independence remains None
    assert _independence({}) is None


# ---------------------------------------------------------------------------
# P0-02: In-chat drill unified evidence, idempotency/409, expiry/snapshot, savepoint
# ---------------------------------------------------------------------------


def _make_drill(db: Session, question: Question, *, expires_delta: timedelta = timedelta(minutes=60)) -> ChatDrill:
    drill = ChatDrill(
        user_id="local",
        message_id=None,
        question_id=question.id,
        expires_at=now() + expires_delta,
        question_fingerprint=agent_actions._fingerprint(f"{question.id}:{question.stem}:{question.answer}"),
    )
    db.add(drill)
    db.commit()
    return drill


def test_p0_02_drill_idempotent_replay_conflict_409_expiry_and_snapshot_check(client, db_session):
    _, _, _, question = _make_quiz_question(db_session)
    drill = _make_drill(db_session, question)

    first = client.post(
        f"/api/chat/sessions/drills/{drill.id}/submit",
        json={"answer": "B", "used_hint": False, "used_answer": False},
    )
    assert first.status_code == 200, first.text
    g1 = first.json()
    assert g1["correct"] is True and g1["independent"] is True

    # Same fingerprint replay returns 200 with identical result, even after expiry
    db_session.get(ChatDrill, drill.id).expires_at = now() - timedelta(minutes=5)
    db_session.commit()
    replay = client.post(
        f"/api/chat/sessions/drills/{drill.id}/submit",
        json={"answer": "B", "used_hint": False, "used_answer": False},
    )
    assert replay.status_code == 200
    assert replay.json() == g1

    # Different answer or different flags on same drill MUST return 409 (never overwrite or bypass expiry)
    conflict_answer = client.post(
        f"/api/chat/sessions/drills/{drill.id}/submit",
        json={"answer": "A", "used_hint": False, "used_answer": False},
    )
    assert conflict_answer.status_code == 409
    conflict_flags = client.post(
        f"/api/chat/sessions/drills/{drill.id}/submit",
        json={"answer": "B", "used_hint": True, "used_answer": False},
    )
    assert conflict_flags.status_code == 409

    # Unsubmitted expired drill returns 410
    expired_drill = _make_drill(db_session, question, expires_delta=timedelta(minutes=-5))
    expired_res = client.post(
        f"/api/chat/sessions/drills/{expired_drill.id}/submit",
        json={"answer": "B", "used_hint": False, "used_answer": False},
    )
    assert expired_res.status_code == 410

    # Snapshot mismatch returns 409
    stale_drill = _make_drill(db_session, question)
    q_row = db_session.get(Question, question.id)
    q_row.answer = "A"
    db_session.commit()
    stale_res = client.post(
        f"/api/chat/sessions/drills/{stale_drill.id}/submit",
        json={"answer": "A", "used_hint": False, "used_answer": False},
    )
    assert stale_res.status_code == 409


def test_p0_02_independent_wrong_drill_uses_unified_evidence_and_mistake_state_machine(client, db_session):
    subj, _, point, question = _make_quiz_question(db_session)
    # Start from a previously closed mistake (redo_passed) to verify cycle + transition event
    mistake = MistakeState(
        user_id="local",
        item_key=f"question:{question.id}",
        question_id=question.id,
        subject_id=subj.id,
        point_ids=[point.id],
        status="redo_passed",
        cycle=1,
        version=2,
        cause="旧错因",
        fix="旧订正",
    )
    db_session.add(mistake)
    db_session.commit()

    drill = _make_drill(db_session, question)
    res = client.post(
        f"/api/chat/sessions/drills/{drill.id}/submit",
        json={"answer": "A", "used_hint": False, "used_answer": False},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["correct"] is False
    assert body["independent"] is True
    assert body["redo_verified"] is False
    assert len(body["evidence_ids"]) == 1

    db_session.expire_all()
    ev = db_session.get(KnowledgeEvidence, body["evidence_ids"][0])
    assert ev is not None
    assert ev.correct is False
    assert ev.independent is True
    # Unified entry ran formal.enrich (direct_subskill_id + family_id + promotion_eligible)
    assert ev.detail.get("direct_subskill_id")
    assert ev.detail.get("family_id")
    assert "promotion_eligible" in ev.detail

    refreshed = db_session.get(MistakeState, mistake.id)
    assert refreshed.status == "pending"
    assert refreshed.cycle == 2
    assert refreshed.version == 3
    assert refreshed.cause is None
    assert refreshed.last_wrong_ref["kind"] == "chat_drill"
    assert refreshed.last_wrong_ref["id"] == drill.id

    transitions = [
        ev_row for ev_row in db_session.scalars(select(LearningEvent).where(LearningEvent.kind == "note"))
        if (ev_row.detail or {}).get("event_type") == "mistake_transition"
        and (ev_row.detail or {}).get("mistake_id") == mistake.id
    ]
    assert len(transitions) == 1
    assert transitions[0].detail["from"] == "redo_passed"
    assert transitions[0].detail["to"] == "pending"


def test_p0_02_integrity_error_savepoint_preserves_unrelated_caller_writes(db_session):
    _, _, point, question = _make_quiz_question(db_session)
    dedupe = f"race:evidence:{question.id}"

    # Pre-commit the winning row to simulate a concurrent writer committing right before our INSERT
    db_session.add(
        KnowledgeEvidence(
            user_id="local",
            knowledge_point_id=point.id,
            question_id=question.id,
            source="review",
            dedupe_key=dedupe,
            correct=True,
            independent=True,
            detail={},
        )
    )
    db_session.commit()

    # Caller performs an unrelated write in the same session and flushes (uncommitted)
    unrelated = Subject(user_id="local", name="无关未提交学科")
    db_session.add(unrelated)
    db_session.flush()

    # Hide the pre-existing row on the initial pre-check so add_evidence hits a real SQLite IntegrityError
    original_scalar = db_session.scalar
    skipped = {"done": False}

    def racing_scalar(stmt, *args, **kwargs):
        if not skipped["done"] and "knowledge_evidence" in str(stmt):
            skipped["done"] = True
            return None
        return original_scalar(stmt, *args, **kwargs)

    db_session.scalar = racing_scalar  # type: ignore[method-assign]
    try:
        ev = add_evidence(
            db_session,
            point,
            source="review",
            dedupe_key=dedupe,
            correct=True,
            independent=True,
            question_id=question.id,
        )
    finally:
        db_session.scalar = original_scalar  # type: ignore[method-assign]

    assert skipped["done"] is True
    assert ev is not None
    assert ev.dedupe_key == dedupe
    db_session.commit()

    # Unrelated write MUST still exist after commit (savepoint did not roll back outer tx)
    with Session(db_session.get_bind()) as verify:
        assert verify.get(Subject, unrelated.id) is not None


# ---------------------------------------------------------------------------
# P1-02: Short SQLite transactions before LLM/retrieval IO & fallback boundary
# ---------------------------------------------------------------------------


def test_p1_02_cold_start_route_wisdom_commits_before_retrieval(db_session, monkeypatch):
    subj = Subject(user_id="local", name="高等数学")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="洛必达法则")
    db_session.add(kp)
    db_session.commit()

    observed = {"committed_nodes": 0, "writer_acquired": False}
    bind = db_session.get_bind()

    def spy_retrieve(db, query, doc_ids, **kwargs):
        with Session(bind) as peer:
            observed["committed_nodes"] = peer.query(WisdomNode).filter_by(subject_id=subj.id).count()
            # Acquiring BEGIN IMMEDIATE on a second connection proves no write lock is held across IO
            peer.execute(text("BEGIN IMMEDIATE"))
            observed["writer_acquired"] = True
            peer.rollback()
        return []

    monkeypatch.setattr(wisdom_router, "retrieve", spy_retrieve)
    result = wisdom_router.route_wisdom(
        db_session,
        "local",
        "洛必达法则怎么用",
        subject_id=subj.id,
    )
    assert result.wisdom_active is True
    assert observed["committed_nodes"] >= 1
    assert observed["writer_acquired"] is True


def test_p1_02_non_streaming_diagnose_commits_before_llm_io(client, db_session, monkeypatch):
    subj = Subject(user_id="local", name="高等数学")
    db_session.add(subj)
    db_session.flush()
    kp = KnowledgePoint(user_id="local", subject_id=subj.id, name="1^∞型极限")
    db_session.add(kp)
    session = ChatSession(user_id="local", title="新对话")
    db_session.add(session)
    db_session.commit()

    # Pre-build spine so target subskill has a verifiable seed contract for DIAGNOSE_STEP
    wisdom_spine.rebuild_subject_spine(db_session, "local", subj.id)
    db_session.commit()
    node = db_session.scalar(select(WisdomNode).where(WisdomNode.subject_id == subj.id))
    assert node is not None

    bind = db_session.get_bind()
    observed = {"llm_called": False, "checks": 0, "memories": 0, "writer_acquired": False}

    class SpyLLM:
        def _inspect(self):
            observed["llm_called"] = True
            with Session(bind) as peer:
                observed["checks"] = peer.query(WisdomMicroCheck).filter_by(session_id=session.id).count()
                observed["memories"] = peer.query(LearnerMemory).filter_by(subject_id=subj.id).count()
                peer.execute(text("BEGIN IMMEDIATE"))
                observed["writer_acquired"] = True
                peer.rollback()

        def chat_with_tools(self, messages, **kwargs):
            from app.services.agent.llm import ToolReply
            self._inspect()
            return ToolReply(chunks=("请先做一下上面的诊断小步。",))

        def chat(self, messages, **kwargs):
            self._inspect()
            return "请先做一下上面的诊断小步。"

    monkeypatch.setattr(router_chat, "get_llm", lambda: SpyLLM())
    orig_route = wisdom_router.route_wisdom

    def force_diagnose(db, uid, q, **kw):
        routed = orig_route(
            db, uid, q, subject_id=subj.id, explicit_stuck=True,
            **{k: v for k, v in kw.items() if k not in {"subject_id", "explicit_stuck"}},
        )
        routed.scope_kind = "unrestricted"
        routed.decision = PolicyDecision("DIAGNOSE_STEP", "diagnostic_probe_step", ("neutral_single_step_probe",), 340)
        return routed

    monkeypatch.setattr(wisdom_router, "route_wisdom", force_diagnose)
    res = client.post(
        f"/api/chat/sessions/{session.id}/messages",
        json={"content": "这道变指数幂极限题我完全卡住了，不知道怎么开始变形", "web_search": "off"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["wisdom"]["micro_check"] is not None
    assert observed["llm_called"] is True
    assert observed["checks"] >= 1
    assert observed["memories"] >= 1
    assert observed["writer_acquired"] is True


@pytest.mark.parametrize("stream", [False, True])
def test_p1_02_model_unavailable_does_not_reinvoke_llm_in_chat_or_stream(client, monkeypatch, stream):
    calls = {"tool": 0, "fallback": 0, "title": 0}

    class UnavailableLLM:
        def chat_with_tools(self, messages, **kwargs):
            calls["tool"] += 1
            raise LLMError("upstream 503")

        def chat(self, messages, **kwargs):
            calls["fallback"] += 1
            return "不应该被再次调用"

        def chat_stream(self, messages, **kwargs):
            calls["fallback"] += 1
            yield "不应该被再次调用"

        def chat_once(self, messages, **kwargs):
            calls["title"] += 1
            return "不应该生成标题"

    llm = UnavailableLLM()
    monkeypatch.setattr(router_chat, "get_llm", lambda: llm)
    monkeypatch.setattr(research, "get_llm", lambda: llm)

    sess = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{sess['id']}/messages"
    # Question triggers agent_engine.run_agent (tool intent) so run_agent hits LLMError -> model_unavailable
    body = {"content": "请帮我查资料并总结洛必达法则的适用前提和常见错题", "web_search": "off"}
    res = client.post(path + ("/stream" if stream else ""), json=body)

    assert calls["tool"] == 1
    assert calls["fallback"] == 0
    assert calls["title"] == 0
    if stream:
        assert res.status_code == 200
        assert "event: error" in res.text
        assert "event: done" not in res.text
    else:
        assert res.status_code == 502
