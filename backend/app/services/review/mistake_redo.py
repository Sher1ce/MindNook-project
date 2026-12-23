"""T41 / B2 错题复做核验：解析多来源作答、独立性判定与门禁转态。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import (
    BlockAttempt, KnowledgeEvidence, KnowledgePoint, LearningEvent, LectureBlock,
    MistakeState, Question, QuizAttempt, ReviewHistory, ReviewItem, now,
)
from ..knowledge.evidence_policy import infer_independence
from ..knowledge.knowledge import points_for_question
from ..knowledge.knowledge_evidence import add_evidence, quiz_receipt_points, recompute_understanding
from .mistake_states import (
    MISSING_EVIDENCE, _clean_key, _existing_claim, _fingerprint, _guard_version,
    _reference_time, _save_claim, _utc, attempt_key, begin_write, beijing_day,
    error, item_key, points_of, record_wrong_answer, redo_ready_at,
    subject_id_for_question, write_transition,
)

class Attempt:
    """归一后的原始作答；任一字段未知都保持 None，绝不当成“独立正确”。

    `attempt_key` 是 T41 审计用的统一键；`evidence_key` 是 B1 原始作答的
    dedupe_key（quiz:{attempt}:{question} / review:{history} / block:{attempt}）。
    复做核验必须复用同一把 B1 键，不能为复做复制一份新证据。
    """

    def __init__(self, *, kind, ref_id, question, question_id, block_id, question_key,
                 graded, correct, independent, occurred_at, source, attempt_key,
                 evidence_key, points=(), strict_points=False):
        self.kind = kind
        self.ref_id = ref_id
        self.question = question
        self.question_id = question_id
        self.block_id = block_id
        self.question_key = question_key
        self.graded = graded
        self.correct = correct
        self.independent = independent
        self.occurred_at = occurred_at
        self.source = source
        self.attempt_key = attempt_key
        self.evidence_key = evidence_key
        self.points = list(points)
        self.strict_points = strict_points


def _independent(*flags) -> bool | None:
    """used_hint/used_answer 为 False 才代表独立；缺字段保持未知。"""
    values = [flag for flag in flags if flag is not None]
    if not values:
        return None
    return not any(flag is True for flag in values)


def _block_attempt_event(db: Session, user_id: str, block_attempt: BlockAttempt):
    """按 BlockAttempt.id 找回同事务写入的判分事件（旧流水可能有多条）。"""
    rows = db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == user_id,
        LearningEvent.block_id == block_attempt.block_id,
        LearningEvent.kind == "practice",
    ).order_by(LearningEvent.created_at.desc(), LearningEvent.id.desc()))
    for row in rows:
        if (row.detail or {}).get("attempt_id") == block_attempt.id:
            return row
    return None


def _event_attempt(db: Session, user_id: str, event: LearningEvent):
    """事件 → (BlockAttempt|None, B1 证据键)；旧事件没有可核实的块作答时退回 event。"""
    attempt_id = (event.detail or {}).get("attempt_id")
    block_attempt = db.get(BlockAttempt, attempt_id) if attempt_id else None
    if block_attempt is not None and (
        block_attempt.user_id != user_id or block_attempt.block_id != event.block_id
    ):
        block_attempt = None
    key = f"block:{block_attempt.id}" if block_attempt is not None else f"event:{event.id}"
    return block_attempt, key


def resolve_attempt(db: Session, user_id: str, ref: dict) -> Attempt:
    kind = (ref or {}).get("kind")
    identifier = (ref or {}).get("id")
    question_key = (ref or {}).get("question_key")
    if kind not in {"quiz_attempt", "review_history", "learning_event", "block_attempt", "manual"}:
        raise error(422, "INVALID_REF", "attempt_ref.kind 不合法")
    if not identifier:
        raise error(422, "INVALID_REF", "attempt_ref.id 不能为空")

    if kind == "quiz_attempt":
        attempt = db.get(QuizAttempt, identifier)
        quiz = attempt.quiz_id if attempt is not None else None
        from ...models import Quiz
        owner = db.get(Quiz, quiz) if quiz else None
        if attempt is None or owner is None or owner.user_id != user_id:
            raise error(422, "INVALID_REF", "找不到这次自测作答")
        result = next((row for row in attempt.results or []
                       if row.get("question_id") == question_key), None)
        if result is None:
            raise error(422, "INVALID_REF", "这次作答里没有该题")
        question = db.get(Question, question_key)
        if question is not None and question.user_id != user_id:
            question = None
        points = [point.id for point in points_for_question(db, question)] if question else []
        graded = result.get("grading_status", "graded") == "graded"
        independent = infer_independence(result)
        frozen_points = quiz_receipt_points(db, attempt, result)
        if frozen_points is not None:
            points = sorted(frozen_points)
            independent = bool(points) if independent is not False else False
        return Attempt(
            kind=kind, ref_id=identifier, question=question, question_id=question_key,
            block_id=None, question_key=question_key, graded=graded,
            correct=result.get("correct") is True, independent=independent,
            occurred_at=_utc(attempt.submitted_at), source="quiz", points=points,
            attempt_key=attempt_key(kind, identifier, question_key),
            evidence_key=f"quiz:{identifier}:{question_key}", strict_points=frozen_points is not None,
        )

    if kind == "review_history":
        history = db.get(ReviewHistory, identifier)
        item = db.get(ReviewItem, history.review_item_id) if history is not None else None
        if history is None or item is None or history.user_id != user_id or item.user_id != user_id:
            raise error(422, "INVALID_REF", "找不到这次复习作答")
        question = db.get(Question, item.question_id)
        if question is not None and question.user_id != user_id:
            question = None
        if question_key and question is not None and question_key != question.id:
            raise error(422, "INVALID_REF", "复习作答与题目不匹配")
        points = [point.id for point in points_for_question(db, question)] if question else []
        # 独立性只认服务端落库的 B1 证据行；旧流水缺字段时保持未知，不默认独立。
        evidence = db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == user_id,
            KnowledgeEvidence.dedupe_key == f"review:{identifier}",
        ))
        independent = evidence.independent if evidence is not None else None
        if evidence is not None and (evidence.used_hint or evidence.used_answer):
            independent = False
        return Attempt(
            kind=kind, ref_id=identifier, question=question,
            question_id=question.id if question is not None else question_key,
            block_id=None, question_key=question_key, graded=True,
            correct=history.correct is True, independent=independent,
            occurred_at=_utc(history.created_at), source="review", points=points,
            attempt_key=attempt_key(kind, identifier),
            evidence_key=f"review:{identifier}",
        )

    if kind in {"learning_event", "block_attempt"}:
        if kind == "learning_event":
            event = db.get(LearningEvent, identifier)
            if event is None or event.user_id != user_id or event.kind != "practice":
                raise error(422, "INVALID_REF", "找不到这次学习记录")
            block_attempt, evidence_key = _event_attempt(db, user_id, event)
        else:
            block_attempt = db.get(BlockAttempt, identifier)
            if block_attempt is None or block_attempt.user_id != user_id:
                raise error(422, "INVALID_REF", "找不到这次讲义块作答")
            event = _block_attempt_event(db, user_id, block_attempt)
            if event is None:
                raise error(422, "INVALID_REF", "这次讲义块作答没有可核实的判分记录")
            evidence_key = f"block:{block_attempt.id}"
        detail = event.detail or {}
        block_id = event.block_id
        question_id = (event.question_id
                       or (block_attempt.question_id if block_attempt is not None else None)
                       or question_key)
        if question_key and question_id and question_key != question_id:
            raise error(422, "INVALID_REF", "学习记录与题目不匹配")
        question = db.get(Question, question_id) if question_id else None
        if question is not None and question.user_id != user_id:
            question = None
        graded = detail.get("graded") is True
        points = []
        if question is not None:
            points = [point.id for point in points_for_question(db, question)]
        elif block_id:
            # 块题没有 questions 行：从事件列/详情与块内题目映射取同用户知识点。
            identifiers = [event.knowledge_point_id, detail.get("knowledge_point_id")]
            identifiers += list(detail.get("knowledge_point_ids") or [])
            block = db.get(LectureBlock, block_id)
            for row in (block.questions or []) if block is not None else []:
                if not isinstance(row, dict):
                    continue
                if str(row.get("id") or row.get("question_id")) != str(question_id):
                    continue
                identifiers.append(row.get("knowledge_point_id"))
            identifiers = list(dict.fromkeys(item for item in identifiers if item))
            points = list(db.scalars(select(KnowledgePoint.id).where(
                KnowledgePoint.id.in_(identifiers),
                KnowledgePoint.user_id == user_id,
            ))) if identifiers else []
        independent = _independent(detail.get("used_hint"), detail.get("used_answer"))
        audit_key = (attempt_key("block_attempt", block_attempt.id)
                     if block_attempt is not None else attempt_key("learning_event", event.id))
        return Attempt(
            kind=kind, ref_id=identifier, question=question, question_id=question_id,
            block_id=block_id, question_key=question_key, graded=graded,
            correct=event.correct is True, independent=independent,
            occurred_at=_utc(event.created_at), source="lesson", points=points,
            attempt_key=audit_key, evidence_key=evidence_key,
        )

    raise error(422, "INVALID_REF", "手录错题没有服务端判分作答，不能用于复做核验")


def _same_or_variant(db: Session, state: MistakeState, attempt: Attempt) -> bool:
    if state.question_id and attempt.question_id and state.question_id == attempt.question_id:
        return True
    known = set(state.point_ids or [])
    return bool(known and set(attempt.points) & known)


def verify_redo(db: Session, user_id: str, state: MistakeState, *,
                attempt_ref: dict, version: int,
                idempotency_key: str = "") -> tuple[MistakeState, bool, str | None, list[str]]:
    begin_write(db)
    key = _clean_key(idempotency_key, "INVALID_REF")
    scope = f"mistake_redo:{state.id}"
    fingerprint = _fingerprint({"attempt_ref": attempt_ref})
    previous = _existing_claim(db, scope, key) if key else None
    if previous is not None:
        if previous.payload_hash != fingerprint:
            raise error(409, "IDEMPOTENCY_CONFLICT", "同一幂等键已用于不同的复做核验")
        if previous.response:
            stored = db.get(MistakeState, state.id)
            return (stored, bool(previous.response.get("verified")),
                    previous.response.get("rejection_reason"),
                    list(previous.response.get("evidence_ids") or []))
    _guard_version(state, version)
    if state.status == "pending":
        raise error(409, "INVALID_TRANSITION", "这道错题还没有提交订正")
    if state.status == "redo_passed":
        raise error(409, "INVALID_TRANSITION", "本轮已复做对，无需再次核验")

    attempt = resolve_attempt(db, user_id, attempt_ref)
    corrected_at = _utc(state.corrected_at) or _utc(state.created_at)
    redo_at = _utc(state.redo_at) or redo_ready_at(corrected_at)
    occurred = _utc(attempt.occurred_at)
    if occurred is None:
        raise error(422, "INVALID_REF", "作答时间无法核实")
    if occurred > _utc(now()) + timedelta(minutes=1):
        raise error(422, "INVALID_REF", "作答时间晚于当前时间，不能作为复做证据")
    if occurred < corrected_at:
        raise error(409, "STALE_ATTEMPT", "这次作答发生在订正之前，不能证明订正有效")
    if occurred < redo_at:
        raise error(409, "TOO_EARLY", "订正后需满 24 小时且跨学习日才能复做核验")
    if beijing_day(occurred) == beijing_day(corrected_at):
        raise error(409, "TOO_EARLY", "复做必须与订正在不同的学习日")
    last_wrong_at = (_reference_time(db, user_id, state.last_wrong_ref)
                     if state.last_wrong_ref else None)
    # 严格早于：同一次作答作为“最近错答”本身提交核验时（回答仍错）由下面的
    # 判分门禁给出 200/verified=false，而不是被时间比较误判为过期。
    if last_wrong_at is not None and occurred < _utc(last_wrong_at):
        raise error(409, "STALE_ATTEMPT",
                    "这次作答早于本轮最近一次错答，不能证明订正有效，请用之后的新作答")
    if not _same_or_variant(db, state, attempt):
        raise error(422, "INVALID_REF", "作答题目与这道错题的知识点不匹配")

    def reject(reason: str) -> tuple[MistakeState, bool, str | None, list[str]]:
        write_transition(db, state, from_status="corrected", to_status="corrected",
                         rejection_reason=reason)
        response = {"verified": False, "rejection_reason": reason, "evidence_ids": []}
        _save_claim(db, scope, key, fingerprint, response)
        return state, False, reason, []

    if not attempt.graded:
        raise error(409, "UNGRADED", "这次作答还没有判分，不能作为复做通过的证据")
    if not attempt.correct:
        return reject("这次作答仍然判错，保持已订正，按复习计划继续")
    if attempt.independent is None:
        return reject("这次作答缺少独立性记录（旧流水），不能认证复做通过")
    if attempt.independent is not True:
        return reject("这次作答看过答案或用了提示，不能算独立完成")
    points = [point for point in points_of(db, state)]
    if not points:
        return reject(MISSING_EVIDENCE)
    # 只给这次原始作答真正覆盖到的知识点写证据；变式题不能顺手给整组点升档。
    touched = {point_id for point_id in attempt.points if point_id}
    targets = [point for point in points if point.id in touched]
    if not targets:
        if attempt.strict_points:
            return reject(MISSING_EVIDENCE)
        targets = points
    evidence_ids: list[str] = []
    created = False
    for point in targets:
        # 复用 B1 原始作答的去重键：同一次作答只有一份证据，复做不能另复制一份。
        existing = db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == user_id,
            KnowledgeEvidence.knowledge_point_id == point.id,
            KnowledgeEvidence.dedupe_key == attempt.evidence_key,
        ))
        if existing is not None:
            if existing.correct is not True or existing.independent is not True:
                return reject("原始作答证据不是独立正确，不能认证复做通过")
            evidence_ids.append(existing.id)
            continue
        row = add_evidence(
            db, point, source="quiz" if attempt.source in {"quiz", "variant"} else
            ("review" if attempt.source == "review" else "lesson"),
            dedupe_key=attempt.evidence_key, correct=True, independent=True,
            used_hint=False, used_answer=False, question_id=attempt.question_id,
            created_at=occurred, detail={"origin_table": "mistake_redo",
                                         "mistake_id": state.id,
                                         "attempt_key": attempt.attempt_key,
                                         "attempt_ref": attempt_ref},
        )
        evidence_ids.append(row.id)
        created = True
    if created:
        for point in targets:
            recompute_understanding(db, point, backfill=False)
    state.status = "redo_passed"
    state.redone_at = _utc(now())
    state.redo_evidence_id = evidence_ids[0] if evidence_ids else None
    state.version = (state.version or 1) + 1
    state.updated_at = now()
    event = write_transition(db, state, from_status="corrected", to_status="redo_passed",
                             evidence_ids=evidence_ids)
    response = {"transition_id": event.id, "verified": True, "rejection_reason": None,
                "evidence_ids": evidence_ids}
    _save_claim(db, scope, key, fingerprint, response)
    return state, True, None, evidence_ids


def record_chat_drill_outcome(
    db: Session,
    user_id: str,
    *,
    drill_id: str,
    question: Question,
    answer: str,
    correct: bool,
    independent: bool,
    evidence_ids: list[str],
    point_ids: list[str],
    occurred_at,
) -> bool:
    """将对话内重测结果路由至错题三态状态机并写审计事件，返回是否通过独立复做核验。"""
    if not correct:
        record_wrong_answer(
            db, user_id=user_id, kind="chat_drill", ref_id=drill_id, question=question,
            answer=answer, graded=True, correct=False, independent=independent,
            occurred_at=occurred_at, point_ids=point_ids,
            subject_id=subject_id_for_question(db, question),
            source="review", reference_answer=question.answer,
        )
        return False
    state = db.scalar(select(MistakeState).where(
        MistakeState.user_id == user_id, MistakeState.item_key == item_key(question.id, None, None),
    ))
    if state is None:
        state = db.scalar(select(MistakeState).where(
            MistakeState.user_id == user_id, MistakeState.question_id == question.id,
        ))
    if state is None:
        return False
    if not independent:
        write_transition(
            db, state, from_status=state.status, to_status=state.status,
            rejection_reason="对话重测使用了提示或查看答案，不能算独立复做通过",
        )
        return False
    from_status = state.status
    state.status = "redo_passed"
    state.corrected_at = state.corrected_at or occurred_at
    state.redone_at = occurred_at
    state.redo_evidence_id = evidence_ids[0] if evidence_ids else None
    state.version = (state.version or 1) + 1
    state.updated_at = occurred_at
    db.flush()
    write_transition(
        db, state, from_status=from_status, to_status="redo_passed", evidence_ids=evidence_ids,
    )
    return True

