"""归纳师：把一次学习整理成待确认的知识点草稿。

输入是该学科 `since` 之后的学习事件（lecture/practice/note）与相关讲义块；
模型只负责归纳，写入 `knowledge_drafts` 的每条草稿都要经过用户确认才会变成知识点。

幂等约定：同一 subject + since（分钟粒度）只生成一批草稿。批次键记在
`knowledge_notes` 上（user + subject + batch_key 唯一），重复请求直接返回该批草稿，
不再调用模型，也不重复写入。
"""
import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..platform.auth_context import current_user_id
from ...llm import get_llm
from ...models import (
    Course, KnowledgeDraft, KnowledgeNote, KnowledgePoint, LearningEvent, LectureBlock,
    Subject,
)
from ..platform import prompts
from .knowledge import normalized_name

NAME_LIMIT = 20
ESSENCE_LIMIT = 50
PITFALL_LIMIT = 50
NOTE_LIMIT = 300
MAX_DRAFTS = 5
MAX_EVENTS = 40
MAX_BLOCKS = 6
EVENT_KINDS = ("lecture", "practice", "note")
BEIJING_OFFSET = timedelta(hours=8)
CONTENT_LIMIT = 600
TEACHING_LIMIT = 800


BOUNDARY_MARKS = ("。", "！", "？", "；", "，", "、")


def _clip(value, limit: int, *, boundary: bool = False) -> str:
    """按字数截断；boundary=True 时尽量在句末/分句标点处收尾，避免半句话。"""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if boundary:
        for mark in BOUNDARY_MARKS:
            index = cut.rfind(mark)
            if index >= limit // 2:
                clipped = cut[:index + 1].strip()
                # 逗号/分号收尾读起来像没说完，改成句号。
                return clipped[:-1] + "。" if mark in "，、；：,;:" else clipped
    return cut


def beijing_today(timestamp: datetime | None = None) -> str:
    """学习日按北京时间划分，与「今日任务」保持一致。"""
    return ((timestamp or datetime.now(timezone.utc).replace(tzinfo=None))
            + BEIJING_OFFSET).date().isoformat()


def resolve_since(since: datetime | None) -> datetime:
    """未指定 since 时归纳“今天”；带时区的输入统一换算成数据库使用的 UTC 无时区时间。"""
    if since is None:
        return datetime.fromisoformat(beijing_today()) - BEIJING_OFFSET
    if since.tzinfo is not None:
        return since.astimezone(timezone.utc).replace(tzinfo=None)
    return since


def batch_key(subject_id: str, since: datetime) -> str:
    return f"{subject_id}:{since.strftime('%Y-%m-%dT%H:%M')}"


def owned_subject(db, subject_id: str) -> Subject:
    subject = db.scalar(select(Subject).where(
        Subject.id == subject_id,
        Subject.user_id == current_user_id(),
    ))
    if subject is None:
        raise HTTPException(404, "未找到指定记录")
    return subject


def session_events(db, subject: Subject, since: datetime) -> list[LearningEvent]:
    rows = list(db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == subject.user_id,
        LearningEvent.subject_id == subject.id,
        LearningEvent.kind.in_(EVENT_KINDS),
        LearningEvent.created_at >= since,
    ).order_by(
        LearningEvent.created_at.desc(), LearningEvent.id.desc(),
    ).limit(MAX_EVENTS)))
    return list(reversed(rows))


def session_blocks(db, subject: Subject,
                   events: list[LearningEvent]) -> list[LectureBlock]:
    """只取事件真正引用过、且属于该用户的讲义块；最近用到的块优先。"""
    identifiers: list[str] = []
    for event in reversed(events):
        if event.block_id and event.block_id not in identifiers:
            identifiers.append(event.block_id)
        if len(identifiers) >= MAX_BLOCKS:
            break
    if not identifiers:
        return []
    rows = {block.id: block for block in db.scalars(select(LectureBlock).join(
        Course, Course.id == LectureBlock.course_id,
    ).where(
        LectureBlock.id.in_(identifiers), Course.user_id == subject.user_id,
    ))}
    return [rows[identifier] for identifier in identifiers if identifier in rows]


def event_payload(event: LearningEvent, blocks: dict[str, LectureBlock]) -> dict:
    detail = event.detail or {}
    block = blocks.get(event.block_id) if event.block_id else None
    data = {
        "kind": event.kind,
        "at": event.created_at.isoformat(timespec="seconds"),
        "block_id": event.block_id,
        "block_title": block.title if block is not None else None,
    }
    if event.correct is not None:
        data["correct"] = event.correct
    if event.duration_ms:
        data["duration_ms"] = event.duration_ms
    for key in ("answer", "feedback", "reason", "pitfall", "title", "text", "quote"):
        value = detail.get(key)
        if value:
            data[key] = _clip(value, 200)
    return data


def block_payload(block: LectureBlock) -> dict:
    return {
        "block_id": block.id,
        "title": block.title or "",
        "content_md": _clip(block.content_md, CONTENT_LIMIT),
        "teaching_md": _clip(block.teaching_md, TEACHING_LIMIT),
    }


def session_payload(subject: Subject, since: datetime, events, blocks) -> dict:
    by_id = {block.id: block for block in blocks}
    return {
        "subject": subject.name,
        "since": since.isoformat(timespec="seconds"),
        "events": [event_payload(event, by_id) for event in events],
        "blocks": [block_payload(block) for block in blocks],
    }


def _strip_fences(content: str) -> str:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


def parse_summary(content: str, block_ids: set[str]) -> dict:
    """校验模型 JSON：名称/本质必填、长度截断、来源块必须真实存在、名称去重。"""
    data = json.loads(_strip_fences(content))
    if isinstance(data, list):
        data = {"drafts": data, "note_md": ""}
    if not isinstance(data, dict):
        raise ValueError("返回不是 JSON 对象")
    raw = data.get("drafts")
    if raw is None:
        raw = data.get("knowledge_points")
    if not isinstance(raw, list):
        raise ValueError("缺少知识点草稿数组")
    drafts: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = _clip(item.get("name"), NAME_LIMIT)
        if not name:
            continue
        key = normalized_name(name)
        if not key or key in seen:
            continue
        essence = _clip(item.get("essence") or item.get("summary"), ESSENCE_LIMIT,
                        boundary=True)
        if not essence:
            continue
        pitfall = _clip(item.get("pitfall") or item.get("detail"), PITFALL_LIMIT,
                        boundary=True)
        block_id = str(item.get("source_block_id") or "").strip() or None
        if block_id not in block_ids:
            block_id = None
        seen.add(key)
        drafts.append({"name": name, "essence": essence,
                       "pitfall": pitfall, "source_block_id": block_id})
        if len(drafts) >= MAX_DRAFTS:
            break
    if raw and not drafts:
        raise ValueError("没有可用的知识点草稿")
    note_md = _clip(data.get("note_md") or data.get("note"), NOTE_LIMIT, boundary=True)
    return {"drafts": drafts, "note_md": note_md}


def generate_summary(payload: dict, block_ids: set[str]) -> dict:
    messages = [
        {"role": "system", "content": prompts.SUMMARIZE_SESSION +
         "\n若没有需要补充的知识点，允许 drafts 为空数组，仍可返回学习笔记。"},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    llm = get_llm()
    for attempt in range(2):
        content = llm.chat(messages, json_mode=True, temperature=0.3, max_tokens=1600)
        try:
            return parse_summary(content, block_ids)
        except (ValueError, TypeError, KeyError):
            if attempt == 1:
                raise HTTPException(502, "模型返回的归纳结果格式不正确，请重试")
            messages.extend([{"role": "assistant", "content": content},
                             prompts.retry_message()])


def draft_payload(draft: KnowledgeDraft) -> dict:
    return {
        "id": draft.id,
        "name": draft.name,
        "essence": draft.essence,
        "pitfall": draft.pitfall,
        "source_block_id": draft.source_block_id,
        "status": draft.status,
    }


def cached_batch(db, user_id: str, subject_id: str, key: str,
                 *, allow_drafts_only: bool = False) -> dict | None:
    note = db.scalar(select(KnowledgeNote).where(
        KnowledgeNote.user_id == user_id,
        KnowledgeNote.subject_id == subject_id,
        KnowledgeNote.batch_key == key,
    ))
    if note is None and not allow_drafts_only:
        return None
    drafts = list(db.scalars(select(KnowledgeDraft).where(
        KnowledgeDraft.user_id == user_id,
        KnowledgeDraft.subject_id == subject_id,
        KnowledgeDraft.batch_key == key,
    ).order_by(KnowledgeDraft.created_at, KnowledgeDraft.id)))
    if note is None and not drafts:
        return None
    return {"drafts": [draft_payload(draft) for draft in drafts],
            "note_md": note.note_md or "" if note is not None else "", "cached": True}


def summarize_session(db, subject_id: str, since: datetime | None = None,
                      *, auto: bool = False) -> dict:
    """归纳一次学习；同一 subject + since（分钟粒度）重复调用返回同一批草稿。"""
    subject = owned_subject(db, subject_id)
    user_id, owned_subject_id = subject.user_id, subject.id
    resolved = resolve_since(since)
    key = batch_key(owned_subject_id, resolved)
    cached = cached_batch(db, user_id, owned_subject_id, key, allow_drafts_only=auto)
    if cached is not None:
        return cached

    events = session_events(db, subject, resolved)
    blocks = session_blocks(db, subject, events)
    if not events:
        # 没有可归纳的学习事实：不调用模型，也不写批次，保持接口可重试。
        return {"drafts": [], "note_md": "", "cached": False}

    generated = generate_summary(
        session_payload(subject, resolved, events, blocks),
        {block.id for block in blocks},
    )
    db.add(KnowledgeNote(
        user_id=user_id, subject_id=owned_subject_id, batch_key=key,
        note_md=generated["note_md"], draft_count=len(generated["drafts"]),
    ))
    if generated["note_md"]:
        # 同批次同事务写入记录 Tab；summary 不会再次成为归纳输入。
        db.add(LearningEvent(
            user_id=user_id, subject_id=owned_subject_id, kind="summary",
            detail={"title": "归纳师笔记", "text": "归纳师笔记：" + generated["note_md"],
                    "batch_key": key},
        ))
    drafts: list[KnowledgeDraft] = []
    for item in generated["drafts"]:
        draft = KnowledgeDraft(
            user_id=user_id, subject_id=owned_subject_id, batch_key=key,
            name=item["name"], essence=item["essence"], pitfall=item["pitfall"],
            source_block_id=item["source_block_id"], status="draft",
        )
        db.add(draft)
        drafts.append(draft)
    try:
        db.flush()
        db.commit()
    except IntegrityError:
        # 并发请求先后到达：后到者放弃本次生成，返回先到者已落库的批次。
        db.rollback()
        note = db.scalar(select(KnowledgeNote).where(
            KnowledgeNote.user_id == user_id,
            KnowledgeNote.subject_id == owned_subject_id,
            KnowledgeNote.batch_key == key,
        ))
        if note is not None:
            cached = cached_batch(db, user_id, owned_subject_id, key)
            if cached is not None:
                return cached
        raise HTTPException(409, "归纳结果写入冲突，请重试")
    return {"drafts": [draft_payload(draft) for draft in drafts],
            "note_md": generated["note_md"], "cached": False}


def list_drafts(db, subject_id: str, status: str = "draft") -> list[KnowledgeDraft]:
    """按状态、生成顺序返回；省略 status 时兼容原来的待确认列表。"""
    if status not in {"draft", "confirmed", "rejected"}:
        raise HTTPException(422, "无效的草稿状态")
    subject = owned_subject(db, subject_id)
    return list(db.scalars(select(KnowledgeDraft).where(
        KnowledgeDraft.user_id == subject.user_id,
        KnowledgeDraft.subject_id == subject.id,
        KnowledgeDraft.status == status,
    ).order_by(KnowledgeDraft.created_at, KnowledgeDraft.id)))


def _existing_point(db, draft: KnowledgeDraft) -> KnowledgePoint | None:
    """同名知识点已存在时复用它，避免同一概念跨批次确认出重复条目。"""
    key = normalized_name(draft.name)
    if not key:
        return None
    rows = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == draft.user_id,
        KnowledgePoint.subject_id == draft.subject_id,
    ))
    return next((point for point in rows if normalized_name(point.name) == key), None)


def confirm_draft(db, draft: KnowledgeDraft, *, commit: bool = True) -> tuple[KnowledgePoint, bool]:
    """确认草稿：创建知识点并标记已确认；重复确认返回同一知识点。"""
    if draft.status == "rejected":
        raise HTTPException(409, "该草稿已被拒绝，不能确认")
    if draft.status == "confirmed" and draft.knowledge_point_id:
        point = db.get(KnowledgePoint, draft.knowledge_point_id)
        if point is not None:
            return point, False
    point = _existing_point(db, draft)
    created = point is None
    if point is None:
        point = KnowledgePoint(
            user_id=draft.user_id, subject_id=draft.subject_id,
            name=draft.name[:200], summary=draft.essence or "",
            detail=draft.pitfall or "",
        )
        db.add(point)
        db.flush()
    draft.status = "confirmed"
    draft.knowledge_point_id = point.id
    if commit:
        db.commit()
    else:
        db.flush()
    return point, created


def confirm_all_drafts(db, subject_id: str) -> int:
    """一笔事务确认该学科全部待处理草稿；重试时只统计本次确认数。"""
    drafts = list_drafts(db, subject_id)
    try:
        for draft in drafts:
            confirm_draft(db, draft, commit=False)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return len(drafts)


def reject_draft(db, draft: KnowledgeDraft) -> KnowledgeDraft:
    if draft.status == "confirmed":
        raise HTTPException(409, "该草稿已确认，不能拒绝")
    if draft.status != "rejected":
        draft.status = "rejected"
        db.commit()
    return draft
