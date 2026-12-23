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
from ...models.curation_models import active_chunk
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ...models import (
    BlockAttempt, Chunk, KnowledgePoint, LearningEvent, LectureBlock,
    MistakeState, Question, QuizAttempt, ReviewHistory, Subject, now,
)
from ...schemas import MistakeListOut, MistakeStateOut
from ..knowledge.knowledge import points_for_question
from .srs import review_date

STATUSES = ("pending", "corrected", "redo_passed")
STATUS_LABELS = {"pending": "待验证", "corrected": "已订正", "redo_passed": "已复做对"}
KINDS = ("manual", "quiz_attempt", "review_history", "learning_event", "chat_drill")
ERROR_TAGS = ("concept", "formula", "calculation", "reading", "method", "other")
ERROR_TAG_LABELS = {
    "concept": "概念不清",
    "formula": "公式/定理记错",
    "calculation": "计算失误",
    "reading": "审题/条件遗漏",
    "method": "方法/思路卡壳",
    "other": "其他",
}
_TAG_KEYWORDS = (
    ("formula", ("公式", "定理", "法条", "性质", "推论", "背错", "记混")),
    ("calculation", ("计算", "算错", "符号", "进位", "正负", "漏乘", "化简", "粗心", "抄错")),
    ("reading", ("审题", "看错", "漏看", "条件", "单位", "题意", "看反")),
    ("concept", ("概念", "定义", "混淆", "理解", "含义", "边界")),
    ("method", ("思路", "方法", "步骤", "卡壳", "不会做", "推导")),
)


def resolve_error_tag(error_tag: str | None, cause: str | None = None) -> str:
    """结构化错因归一：显式合法标签优先，否则按错因文本确定性归类。"""
    if error_tag is not None:
        tag = error_tag.strip()
        if tag not in ERROR_TAGS:
            raise error(422, "INVALID_CORRECTION", "不支持的错因标签")
        return tag
    text_cause = (cause or "").strip()
    if text_cause:
        for tag, keywords in _TAG_KEYWORDS:
            if any(word in text_cause for word in keywords):
                return tag
    return "other"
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
    prefix = {"review_history": "review_history", "block_attempt": "block_attempt",
              "learning_event": "learning_event", "chat_drill": "chat_drill"}.get(kind, "manual")
    return f"{prefix}:{ref_id}"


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
    from ...models import Document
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
                     error_tag: str | None = None,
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
            "error_tag": error_tag,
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
            "at": row.created_at, "cause": detail.get("cause"),
            "error_tag": detail.get("error_tag"), "fix": detail.get("fix"),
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
        stem=stem, cause=state.cause,
        error_tag=state.error_tag or (resolve_error_tag(None, state.cause) if state.cause else None),
        fix=state.fix, cycle=state.cycle,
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
    if state is None and qid is not None:
        state = db.scalar(select(MistakeState).where(
            MistakeState.user_id == user_id, MistakeState.question_id == qid))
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
        state.error_tag = None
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
    from ...models import IdempotentRequest
    return db.scalar(select(IdempotentRequest).where(
        IdempotentRequest.user_id == _current_user_id(db), IdempotentRequest.scope == scope,
        IdempotentRequest.key == key))


def _current_user_id(db: Session) -> str:
    from ..platform.auth_context import current_user_id
    return current_user_id()


def _save_claim(db: Session, scope: str, key: str | None, fingerprint: str, response: dict) -> None:
    if key is None:
        return
    from ...models import IdempotentRequest, new_id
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
                     error_tag: str | None = None,
                     idempotency_key: str = "") -> tuple[MistakeState, str]:
    begin_write(db)
    cause_text = _clean_text(cause, "错因")
    fix_text = _clean_text(fix, "订正方法")
    resolved_tag = resolve_error_tag(error_tag, cause_text)
    key = _clean_key(idempotency_key, "INVALID_CORRECTION")
    scope = f"mistake_correction:{state.id}"
    fp_body = {"cause": cause_text, "fix": fix_text}
    if error_tag is not None:
        fp_body["error_tag"] = resolved_tag
    fingerprint = _fingerprint(fp_body)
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
    state.error_tag = resolved_tag
    state.fix = fix_text
    state.status = "corrected"
    state.corrected_at = corrected_at
    state.redo_at = redo_ready_at(corrected_at)
    from ..automation import correction
    correction(db, state)
    state.redone_at = None
    state.redo_evidence_id = None
    state.calibration_reason = None
    state.version = (state.version or 1) + 1
    state.updated_at = now()
    event = write_transition(db, state, from_status=from_status, to_status="corrected",
                             cause=cause_text, error_tag=resolved_tag, fix=fix_text)
    response = {"transition_id": event.id}
    _save_claim(db, scope, key, fingerprint, response)
    return state, event.id


# ---------------------------------------------------------------------------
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
    from ...models import Chapter, Document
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

from .mistake_redo import (  # noqa: E402, F401
    Attempt, _block_attempt_event, _event_attempt, _independent,
    _same_or_variant, record_chat_drill_outcome, resolve_attempt, verify_redo,
)
