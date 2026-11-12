"""T41 / B2 错题三态：待验证 → 已订正 → 已复做对。

设计选择：独立 `mistake_states` 表，不扩展 `questions`、不借用
`ReviewItem.status`。理由：
* `ReviewItem` 是复习调度状态（learning/mastered），由 SRS 算法驱动；
  把三态塞进去会和间隔算法互相覆盖，也违反“不改 SRS”。
* `questions` 是题库主体，错题状态是“一次学习事件”，同一题可以再次错、
  进入下一轮 cycle；列放到题库上会丢掉历史轮次。
* 原始作答快照 + `LearningEvent(kind="note")` 审计事件分开保存，
  转态历史不可覆盖，删除原题后仍可追溯。

状态机门禁（服务端强制）：
1. 已判错 / 用户手录 → pending。
2. pending → corrected：必须提交 cause + fix，写订正时间与 redo_at（+24h），
   不写正确证据、不升掌握度。
3. corrected → redo_passed：只接受**服务端已判**的新作答，且时间满足
   redo_at、跨学习日；自评、旧答案、看答案/用提示都不算。
4. 再次答错：cycle + 1 → pending，旧 cause/fix/证据保留在审计事件里。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from ..curation_models import active_chunk
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ..models import (
    BlockAttempt, Chunk, KnowledgeEvidence, KnowledgePoint, LearningEvent, LectureBlock,
    MistakeState, Question, QuizAttempt, ReviewHistory, ReviewItem, Subject, now,
)
from ..schemas import MistakeListOut, MistakeStateOut
from .knowledge import points_for_question
from .knowledge_evidence import add_evidence, recompute_understanding
from .srs import review_date

STATUSES = ("pending", "corrected", "redo_passed")
STATUS_LABELS = {"pending": "待验证", "corrected": "已订正", "redo_passed": "已复做对"}
KINDS = ("manual", "quiz_attempt", "review_history", "learning_event")
REDO_DELAY = timedelta(hours=24)
TEXT_MIN, TEXT_MAX = 1, 2000
MISSING_EVIDENCE = "缺少知识点关联，无法写入复做证据，待人工校准"

BEIJING = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# 错误体：{detail:{code,message}}，与 T41 契约一致
# ---------------------------------------------------------------------------

def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


def _utc(timestamp: datetime | None) -> datetime | None:
    if timestamp is not None and timestamp.tzinfo is not None:
        return timestamp.astimezone(timezone.utc).replace(tzinfo=None)
    return timestamp


def beijing_day(timestamp: datetime) -> object:
    return review_date(_utc(timestamp))


# ---------------------------------------------------------------------------
# 键与引用
# ---------------------------------------------------------------------------

def item_key(question_id: str | None, block_id: str | None, question_key: str | None) -> str:
    if question_id:
        return f"question:{question_id}"
    if block_id:
        return f"block:{block_id}:{question_key or ''}"
    return f"question:{question_key or ''}"


def attempt_key(kind: str, ref_id: str | None, question_key: str | None = None) -> str:
    if kind == "quiz_attempt":
        return f"quiz_attempt:{ref_id}:{question_key or ''}"
    if kind == "review_history":
        return f"review_history:{ref_id}"
    if kind == "block_attempt":
        return f"block_attempt:{ref_id}"
    if kind == "learning_event":
        return f"learning_event:{ref_id}"
    return f"manual:{ref_id}"


def ref_out(ref: dict | None) -> dict | None:
    if not ref:
        return None
    return {"kind": ref.get("kind"), "id": ref.get("id"),
            "question_key": ref.get("question_key")}


def redo_ready_at(corrected_at: datetime) -> datetime:
    """可重做时间：满 24 小时，且必须落在与订正不同的北京时间学习日。"""
    ready = corrected_at + REDO_DELAY
    while beijing_day(ready) == beijing_day(corrected_at):
        ready += timedelta(hours=1)
    return ready


# ---------------------------------------------------------------------------
# 来源定位（读接口不制造来源）
# ---------------------------------------------------------------------------

def _page_of(locator: str | None) -> int | None:
    """只认已经存在的物理页标记；不猜、不由正文长度倒推页码。"""
    if not locator:
        return None
    text = str(locator).strip()
    for prefix in ("第", "p.", "P.", "page ", "Page "):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.removesuffix("页").strip()
    return int(text) if text.isdigit() and int(text) > 0 else None


def question_source(db: Session, question: Question | None) -> dict | None:
    document_id = getattr(question, "source_document_id", None)
    if not document_id:
        return None
    chunk = db.scalar(select(Chunk).where(active_chunk(), 
        Chunk.document_id == document_id, Chunk.user_id == question.user_id,
    ).order_by(Chunk.ordinal, Chunk.id).limit(1))
    if chunk is None:
        return None
    return source_out(db, document_id, chunk)


def source_out(db: Session, document_id: str, chunk: Chunk | None = None,
               title: str | None = None) -> dict | None:
    if chunk is None:
        chunk = db.scalar(select(Chunk).where(active_chunk(), 
            Chunk.document_id == document_id).order_by(Chunk.ordinal, Chunk.id).limit(1))
    from ..models import Document
    document = db.get(Document, document_id)
    if document is None:
        return None
    page = _page_of(chunk.locator) if chunk is not None else None
    return {
        "doc_id": document_id,
        "doc_title": title or document.title,
        "chunk_id": chunk.id if chunk is not None else None,
        "page_no": page,
        "label": document.title,
        "url": None,
    }


# ---------------------------------------------------------------------------
# 审计事件
# ---------------------------------------------------------------------------

def write_transition(db: Session, state: MistakeState, *, from_status: str | None,
                     to_status: str, cause: str | None = None, fix: str | None = None,
                     evidence_ids: list[str] | None = None,
                     rejection_reason: str | None = None) -> LearningEvent:
    event = LearningEvent(
        user_id=state.user_id, subject_id=None, kind="note",
        detail={
            "event_type": "mistake_transition",
            "mistake_id": state.id,
            "item_key": state.item_key,
            "cycle": state.cycle,
            "from": from_status,
            "to": to_status,
            "cause": cause,
            "fix": fix,
            "origin_ref": state.origin_ref,
            "last_wrong_ref": state.last_wrong_ref,
            "evidence_ids": evidence_ids or [],
            "rejection_reason": rejection_reason,
            "version": state.version,
        },
    )
    db.add(event)
    db.flush()
    return event


def transition_rows(db: Session, state: MistakeState) -> list[dict]:
    rows = db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == state.user_id, LearningEvent.kind == "note",
    ).order_by(LearningEvent.created_at, LearningEvent.id))
    items = []
    for row in rows:
        detail = row.detail or {}
        if detail.get("event_type") != "mistake_transition":
            continue
        if detail.get("mistake_id") != state.id:
            continue
        items.append({
            "id": row.id, "from": detail.get("from"), "to": detail.get("to"),
            "at": row.created_at, "cause": detail.get("cause"), "fix": detail.get("fix"),
            "rejection_reason": detail.get("rejection_reason"),
            "version": detail.get("version"),
        })
    return items


# ---------------------------------------------------------------------------
# 序列化
# ---------------------------------------------------------------------------

def points_of(db: Session, state: MistakeState) -> list[KnowledgePoint]:
    ids = [item for item in (state.point_ids or []) if item]
    if not ids:
        return []
    return list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.id.in_(ids), KnowledgePoint.user_id == state.user_id,
    ).order_by(KnowledgePoint.name)))


def question_of(db: Session, state: MistakeState) -> Question | None:
    if not state.question_id:
        return None
    question = db.get(Question, state.question_id)
    return question if question is not None and question.user_id == state.user_id else None


def mistake_out(db: Session, state: MistakeState, *, transitions: bool = True) -> MistakeStateOut:
    question = question_of(db, state)
    points = points_of(db, state)
    subject = db.get(Subject, state.subject_id) if state.subject_id else None
    snapshot = state.origin_snapshot or {}
    stem = question.stem if question is not None else (snapshot.get("stem") or None)
    source = question_source(db, question)
    if source is None and state.block_id:
        block = db.get(LectureBlock, state.block_id)
        document_ids = list((block.source_doc_ids or [])) if block is not None else []
        if document_ids:
            source = source_out(db, document_ids[0])
    last_wrong_at = None
    if state.last_wrong_ref:
        last_wrong_at = _reference_time(db, state.user_id, state.last_wrong_ref)
    return MistakeStateOut(
        id=state.id, item_key=state.item_key, status=state.status,
        question_id=state.question_id, block_id=state.block_id,
        question_key=state.question_key, subject_id=state.subject_id,
        subject_name=subject.name if subject is not None else None,
        point_ids=[point.id for point in points],
        point_names=[point.name for point in points],
        stem=stem, cause=state.cause, fix=state.fix, cycle=state.cycle,
        version=state.version, origin_ref=ref_out(state.origin_ref),
        last_wrong_ref=ref_out(state.last_wrong_ref),
        last_attempt_ref=ref_out(state.last_wrong_ref), last_wrong_at=last_wrong_at,
        source=source, origin_snapshot=snapshot or None,
        corrected_at=state.corrected_at, redo_at=state.redo_at, redone_at=state.redone_at,
        redo_evidence_id=state.redo_evidence_id,
        calibration_reason=state.calibration_reason,
        transitions=transition_rows(db, state) if transitions else [],
        created_at=state.created_at, updated_at=state.updated_at,
    )


def _reference_time(db: Session, user_id: str, ref: dict) -> datetime | None:
    kind, identifier = ref.get("kind"), ref.get("id")
    if kind == "quiz_attempt" and identifier:
        attempt = db.get(QuizAttempt, identifier)
        return attempt.submitted_at if attempt is not None else None
    if kind == "review_history" and identifier:
        history = db.get(ReviewHistory, identifier)
        return history.created_at if history is not None else None
    if kind in {"learning_event", "block_attempt"} and identifier:
        event = db.get(LearningEvent, identifier) if kind == "learning_event" else None
        if event is not None:
            return event.created_at
        block_attempt = db.get(BlockAttempt, identifier)
        if block_attempt is not None and block_attempt.user_id == user_id:
            return block_attempt.created_at
    return None


# ---------------------------------------------------------------------------
# 写入：错答适配器
# ---------------------------------------------------------------------------

def _snapshot(question: Question | None, *, answer: str, reference_answer: str | None,
              graded: bool | None, correct: bool | None, independent: bool | None,
              source: str, occurred_at: datetime, key: str, stem: str | None = None,
              explanation: str | None = None) -> dict:
    return {
        "stem": stem if stem is not None else getattr(question, "stem", None),
        "answer": answer, "reference_answer": reference_answer,
        "explanation": explanation, "graded": graded, "correct": correct,
        "independent": independent, "source": source,
        "occurred_at": occurred_at.isoformat(), "attempt_key": key,
    }


def record_wrong_answer(db: Session, *, user_id: str, kind: str, ref_id: str | None,
                        question: Question | None = None, block_id: str | None = None,
                        question_key: str | None = None, answer: str = "",
                        graded: bool | None = False, correct: bool | None = False,
                        independent: bool | None = None, occurred_at: datetime | None = None,
                        point_ids: list[str] | None = None, subject_id: str | None = None,
                        calibration_reason: str | None = None, source: str = "quiz",
                        stem: str | None = None, reference_answer: str | None = None,
                        explanation: str | None = None) -> MistakeState | None:
    """一次已判错（或手录）作答 → pending 错题；同一题再次错答进入下一轮。

    未知判分不要调用：调用方必须先确认 graded 与 correct，避免用 False 占位造错题。
    """
    if kind not in KINDS:
        raise ValueError("未知错题来源")
    qid = question.id if question is not None else None
    key = item_key(qid, block_id, question_key)
    occurred = occurred_at or now()
    ref = {"kind": kind, "id": ref_id, "question_key": question_key or qid}
    reference = point_ids
    if reference is None and question is not None:
        reference = [point.id for point in points_for_question(db, question)]
    reference = list(dict.fromkeys(item for item in (reference or []) if item)) or None
    snapshot = _snapshot(question, answer=answer, reference_answer=reference_answer,
                         graded=graded, correct=correct, independent=independent,
                         source=source, occurred_at=occurred,
                         key=attempt_key(kind, ref_id, question_key or qid),
                         stem=stem, explanation=explanation)
    state = db.scalar(select(MistakeState).where(
        MistakeState.user_id == user_id, MistakeState.item_key == key))
    if state is None:
        state = MistakeState(
            user_id=user_id, item_key=key, question_id=qid, block_id=block_id,
            question_key=question_key, subject_id=subject_id,
            point_ids=reference or [], status="pending", cycle=1, version=1,
            origin_ref=ref, last_wrong_ref=ref, origin_snapshot=snapshot,
            calibration_reason=calibration_reason,
        )
        db.add(state)
        db.flush()
        # 首次识别不是“转态”，不写审计事件；后续每次状态变化都留事件。
        return state
    if state.status != "pending":
        # 已订正期间再次答错：按 T41 保持「已订正」，由 SRS 继续调度（复做核验会记录反馈）；
        # 只有本轮已复做对（闭环）后再次答错，才进入下一轮 cycle。
        if state.status == "corrected":
            state.last_wrong_ref = ref
            if reference:
                state.point_ids = reference
            state.updated_at = now()
            db.flush()
            return state
        previous = {"status": state.status, "cause": state.cause, "fix": state.fix,
                    "corrected_at": _iso(state.corrected_at), "redo_at": _iso(state.redo_at),
                    "redone_at": _iso(state.redone_at),
                    "redo_evidence_id": state.redo_evidence_id}
        state.cycle = (state.cycle or 1) + 1
        state.status = "pending"
        state.cause = None
        state.fix = None
        state.corrected_at = None
        state.redo_at = None
        state.redone_at = None
        state.redo_evidence_id = None
        state.version = (state.version or 1) + 1
        state.last_wrong_ref = ref
        state.calibration_reason = calibration_reason
        if reference:
            state.point_ids = reference
        if subject_id and not state.subject_id:
            state.subject_id = subject_id
        state.updated_at = now()
        db.flush()
        write_transition(db, state, from_status=previous["status"], to_status="pending")
        return state
    state.last_wrong_ref = ref
    if reference:
        state.point_ids = reference
    if subject_id and not state.subject_id:
        state.subject_id = subject_id
    state.updated_at = now()
    db.flush()
    return state


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


# ---------------------------------------------------------------------------
# 乐观锁 + 幂等（同事务落库）
# ---------------------------------------------------------------------------

def _fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _clean_key(key: str | None, code: str) -> str | None:
    if key is None or not str(key).strip():
        return None
    key = str(key).strip()
    if len(key) > 200:
        raise error(422, code, "幂等键长度必须在 1–200 个字符之间")
    return key


def _existing_claim(db: Session, scope: str, key: str):
    from ..models import IdempotentRequest
    return db.scalar(select(IdempotentRequest).where(
        IdempotentRequest.user_id == _current_user_id(db), IdempotentRequest.scope == scope,
        IdempotentRequest.key == key))


def _current_user_id(db: Session) -> str:
    from ..config import get_settings
    return get_settings().default_user_id


def _save_claim(db: Session, scope: str, key: str | None, fingerprint: str, response: dict) -> None:
    if key is None:
        return
    from ..models import IdempotentRequest, new_id
    db.add(IdempotentRequest(
        user_id=_current_user_id(db), scope=scope, key=key, payload_hash=fingerprint,
        token=new_id(), status="completed", response=response,
        lease_expires_at=now() + timedelta(minutes=15),
    ))


def begin_write(db: Session) -> None:
    """把「读版本 → 写状态」放进同一个 SQLite 写事务，避免并发双写都通过版本检查。"""
    if db.in_transaction():
        return
    try:
        db.execute(text("BEGIN IMMEDIATE"))
    except OperationalError:
        raise error(409, "VERSION_CONFLICT", "这条错题正在被并发更新，请重试")


def _guard_version(state: MistakeState, version: int) -> None:
    if int(version or 0) != int(state.version or 0):
        raise error(409, "VERSION_CONFLICT", "这条错题已被更新，请刷新后重试")


# ---------------------------------------------------------------------------
# 订正
# ---------------------------------------------------------------------------

def _clean_text(value: str, field: str) -> str:
    text = (value or "").strip()
    if len(text) < TEXT_MIN:
        raise error(422, "INVALID_CORRECTION", f"{field}不能为空")
    if len(text) > TEXT_MAX:
        raise error(422, "INVALID_CORRECTION", f"{field}不能超过 {TEXT_MAX} 个字符")
    return text


def apply_correction(db: Session, user_id: str, state: MistakeState, *,
                     cause: str, fix: str, version: int,
                     idempotency_key: str = "") -> tuple[MistakeState, str]:
    begin_write(db)
    cause_text = _clean_text(cause, "错因")
    fix_text = _clean_text(fix, "订正方法")
    key = _clean_key(idempotency_key, "INVALID_CORRECTION")
    scope = f"mistake_correction:{state.id}"
    fingerprint = _fingerprint({"cause": cause_text, "fix": fix_text})
    previous = _existing_claim(db, scope, key) if key else None
    if previous is not None:
        if previous.payload_hash != fingerprint:
            raise error(409, "IDEMPOTENCY_CONFLICT", "同一幂等键已用于不同的订正内容")
        if previous.response:
            stored = db.get(MistakeState, state.id)
            return stored, previous.response.get("transition_id")
    _guard_version(state, version)
    if state.status == "redo_passed":
        raise error(409, "INVALID_TRANSITION", "本轮已复做对，需等再次错答进入新一轮后才可订正")
    from_status = state.status
    corrected_at = _utc(now())
    state.cause = cause_text
    state.fix = fix_text
    state.status = "corrected"
    state.corrected_at = corrected_at
    state.redo_at = redo_ready_at(corrected_at)
    state.redone_at = None
    state.redo_evidence_id = None
    state.calibration_reason = None
    state.version = (state.version or 1) + 1
    state.updated_at = now()
    event = write_transition(db, state, from_status=from_status, to_status="corrected",
                             cause=cause_text, fix=fix_text)
    response = {"transition_id": event.id}
    _save_claim(db, scope, key, fingerprint, response)
    return state, event.id


# ---------------------------------------------------------------------------
# 复做核验
# ---------------------------------------------------------------------------

class Attempt:
    """归一后的原始作答；任一字段未知都保持 None，绝不当成“独立正确”。

    `attempt_key` 是 T41 审计用的统一键；`evidence_key` 是 B1 原始作答的
    dedupe_key（quiz:{attempt}:{question} / review:{history} / block:{attempt}）。
    复做核验必须复用同一把 B1 键，不能为复做复制一份新证据。
    """

    def __init__(self, *, kind, ref_id, question, question_id, block_id, question_key,
                 graded, correct, independent, occurred_at, source, attempt_key,
                 evidence_key, points=()):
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
        from ..models import Quiz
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
        used_hint, used_answer = result.get("used_hint"), result.get("used_answer")
        independent = None if used_hint is None and used_answer is None else (
            used_hint is not True and used_answer is not True)
        return Attempt(
            kind=kind, ref_id=identifier, question=question, question_id=question_key,
            block_id=None, question_key=question_key, graded=graded,
            correct=result.get("correct") is True, independent=independent,
            occurred_at=_utc(attempt.submitted_at), source="quiz", points=points,
            attempt_key=attempt_key(kind, identifier, question_key),
            evidence_key=f"quiz:{identifier}:{question_key}",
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
    targets = [point for point in points if point.id in touched] or points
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


# ---------------------------------------------------------------------------
# 查询
# ---------------------------------------------------------------------------

def owned_state(db: Session, user_id: str, mistake_id: str) -> MistakeState:
    state = db.get(MistakeState, mistake_id)
    if state is None or state.user_id != user_id:
        raise error(404, "NOT_FOUND", "未找到指定错题")
    return state


def list_states(db: Session, user_id: str, *, status: str | None = None,
                subject_id: str | None = None, offset: int = 0,
                limit: int = 50) -> MistakeListOut:
    query = select(MistakeState).where(MistakeState.user_id == user_id)
    if status is not None:
        if status not in STATUSES:
            raise error(422, "INVALID_REF", "status 只支持 pending/corrected/redo_passed")
        query = query.where(MistakeState.status == status)
    if subject_id is not None:
        query = query.where(MistakeState.subject_id == subject_id)
    from sqlalchemy import func
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(db.scalars(query.order_by(
        MistakeState.created_at.desc(), MistakeState.id.desc()).offset(offset).limit(limit)))
    return MistakeListOut(items=[mistake_out(db, row) for row in rows], total=total)


def redo_due(db: Session, user_id: str, timestamp: datetime | None = None,
             limit: int = 20) -> list[MistakeState]:
    timestamp = timestamp or now()
    return list(db.scalars(select(MistakeState).where(
        MistakeState.user_id == user_id, MistakeState.status == "corrected",
        MistakeState.redo_at.is_not(None), MistakeState.redo_at <= timestamp,
    ).order_by(MistakeState.redo_at, MistakeState.id).limit(limit)))


def subject_id_for_question(db: Session, question: Question | None) -> str | None:
    if question is None:
        return None
    from ..models import Chapter, Document
    if question.chapter_id:
        chapter = db.get(Chapter, question.chapter_id)
        if chapter is not None and chapter.subject_id:
            return chapter.subject_id
    if question.source_document_id:
        document = db.get(Document, question.source_document_id)
        if document is not None and document.subject_id:
            return document.subject_id
    for point in points_for_question(db, question):
        if point.subject_id:
            return point.subject_id
    return None
