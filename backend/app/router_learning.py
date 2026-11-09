"""T40 学习闭环 MVP：助教人设卡片、讲义块、作答事件与学习档案。

记录员约定：`block_attempts` 与 `learning_events` 在同一事务写入；提交带
`idempotency_key` 时重复请求直接返回已有事件，不重复计分。
"""
import re
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import (
    ASSISTANT_STYLE_DEFAULT, BlockAttempt, Course, KnowledgePoint, LectureBlock,
    LearningEvent, Subject, SubjectAssistant, now,
)
from .schemas import (
    AssistantIn, AssistantOut, BlockSubmitIn, BlockSubmitOut, LearningEventIn,
    LearningEventOut, LectureBlockOut,
)
from .services.documents import owned
from .services.quiz import grade_question

router = APIRouter(tags=["学习闭环"])

BLOCK_CHAR_LIMIT = 800
HEADING_PATTERN = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
TITLE_PATTERN = re.compile(r"^#\s+")


# ---------------------------------------------------------------------------
# 助教人设卡片
# ---------------------------------------------------------------------------

def assistant_out(row: SubjectAssistant) -> AssistantOut:
    style = dict(ASSISTANT_STYLE_DEFAULT)
    style.update(row.style or {})
    return AssistantOut(
        subject_id=row.subject_id, persona=row.persona or "", style=style,
        contract=row.contract or "", version=row.version, updated_at=row.updated_at,
    )


def assistant_row(db: Session, subject: Subject, *, create: bool) -> SubjectAssistant:
    """读取/惰性创建人设行；并发创建时以数据库主键为准。"""
    row = db.scalar(select(SubjectAssistant).where(
        SubjectAssistant.subject_id == subject.id,
        SubjectAssistant.user_id == subject.user_id,
    ))
    if row is not None or not create:
        return row
    row = SubjectAssistant(
        subject_id=subject.id, user_id=subject.user_id, persona="",
        style=dict(ASSISTANT_STYLE_DEFAULT), contract="", version=1,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        row = db.scalar(select(SubjectAssistant).where(
            SubjectAssistant.subject_id == subject.id,
            SubjectAssistant.user_id == subject.user_id,
        ))
        if row is None:
            raise HTTPException(409, "助教设置写入冲突，请重试")
    return row


@router.get("/subjects/{subject_id}/assistant", response_model=AssistantOut)
def get_assistant(subject_id: str, db: Session = Depends(get_db)):
    subject = owned(db, Subject, subject_id)
    row = assistant_row(db, subject, create=True)
    db.commit()
    return assistant_out(row)


@router.put("/subjects/{subject_id}/assistant", response_model=AssistantOut)
def put_assistant(subject_id: str, body: AssistantIn, db: Session = Depends(get_db)):
    subject = owned(db, Subject, subject_id)
    row = assistant_row(db, subject, create=True)
    values = body.model_dump(exclude_unset=True)
    if values.get("persona") is not None:
        row.persona = values["persona"]
    if values.get("style") is not None:
        style = dict(ASSISTANT_STYLE_DEFAULT)
        style.update(values["style"])
        row.style = style
    if values.get("contract") is not None:
        row.contract = values["contract"]
    row.version = (row.version or 0) + 1
    row.updated_at = now()
    db.commit()
    return assistant_out(row)


# ---------------------------------------------------------------------------
# 讲义块生成与读取
# ---------------------------------------------------------------------------

def split_lecture(content_md: str, lesson_title: str,
                  limit: int = BLOCK_CHAR_LIMIT) -> list[tuple[str, str]]:
    """按 `##`/`###` 标题切块；完全没有标题时按每 limit 字硬切。"""
    text = (content_md or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    sections, has_heading = split_sections(text)
    if has_heading and sections:
        return [(title or lesson_title, content) for title, content in sections]
    chunks = [text[index:index + limit] for index in range(0, len(text), limit)]
    if len(chunks) == 1:
        return [(lesson_title, chunks[0])]
    return [(f"{lesson_title}（{index + 1}/{len(chunks)}）", chunk)
            for index, chunk in enumerate(chunks)]


def split_sections(text: str) -> tuple[list[tuple[str | None, str]], bool]:
    """返回 (标题, 正文) 列表与是否出现过标题；标题行本身不进入正文。"""
    sections: list[tuple[str | None, str]] = []
    title: str | None = None
    buffer: list[str] = []
    has_heading = False
    for line in text.split("\n"):
        match = HEADING_PATTERN.match(line)
        if match:
            body = "\n".join(buffer).strip()
            if title is not None:
                sections.append((title, body))
            elif body:
                sections.append((None, body))
            title, buffer = match.group(2).strip(), []
            has_heading = True
        elif title is None and TITLE_PATTERN.match(line):
            # 课内 H1 通常就是课时标题，丢弃以避免生成只有标题的空块。
            continue
        else:
            buffer.append(line)
    body = "\n".join(buffer).strip()
    if title is not None:
        sections.append((title, body))
    elif body:
        sections.append((None, body))
    return [(name, body) for name, body in sections if body], has_heading


def owned_block(db: Session, block_id: str) -> tuple[LectureBlock, Course]:
    """块本身不带 user_id，通过所属课程做归属校验，越权与不存在统一 404。"""
    row = db.execute(select(LectureBlock, Course).join(
        Course, Course.id == LectureBlock.course_id,
    ).where(
        LectureBlock.id == block_id,
        Course.user_id == get_settings().default_user_id,
    )).first()
    if row is None:
        raise HTTPException(404, "未找到指定记录")
    return row[0], row[1]


def lesson_blocks(db: Session, lesson_id: str) -> list[LectureBlock]:
    return list(db.scalars(select(LectureBlock).where(
        LectureBlock.lesson_id == lesson_id,
    ).order_by(LectureBlock.order_index, LectureBlock.created_at, LectureBlock.id)))


@router.post("/courses/{course_id}/lessons/{lesson_id}/blocks",
             response_model=list[LectureBlockOut])
def create_blocks(course_id: str, lesson_id: str, db: Session = Depends(get_db)):
    """生成课时讲义块；同一课时已生成时直接返回已有块（幂等）。"""
    from .services.courses import lesson_for

    course = owned(db, Course, course_id)
    lesson = lesson_for(db, course, lesson_id)
    existing = lesson_blocks(db, lesson.id)
    if existing:
        return existing
    source_doc_ids = list(course.source_document_ids or [])
    parts = split_lecture(lesson.content_md or "", lesson.title or "课时")
    if not parts:
        return []
    for index, (title, content) in enumerate(parts):
        db.add(LectureBlock(
            course_id=course.id, lesson_id=lesson.id, order_index=index,
            title=title, content_md=content, questions=[],
            source_doc_ids=list(source_doc_ids), version=1, status="ready",
        ))
    try:
        db.commit()
    except IntegrityError:
        # 并发请求先后写入：后到者放弃本次写入，返回先到者已落库的块。
        db.rollback()
        existing = lesson_blocks(db, lesson.id)
        if not existing:
            raise HTTPException(409, "讲义块生成冲突，请重试")
        return existing
    return lesson_blocks(db, lesson.id)


@router.get("/learning/blocks/{block_id}", response_model=LectureBlockOut)
def get_block(block_id: str, db: Session = Depends(get_db)):
    block, _course = owned_block(db, block_id)
    return block


# ---------------------------------------------------------------------------
# 作答与判分
# ---------------------------------------------------------------------------

def match_question(questions, question_id: str | None) -> dict | None:
    if not question_id:
        return None
    for item in questions or []:
        if not isinstance(item, dict):
            continue
        identifier = item.get("id") or item.get("question_id")
        if identifier is not None and str(identifier) == question_id:
            return item
    return None


def grade_block_answer(question: dict | None, answer: str):
    """命中块内题目时复用既有判分；否则返回待批改状态。"""
    if question is None:
        return None, "已记录，等待批改", None, None
    graded = SimpleNamespace(
        id=question.get("id"),
        type=str(question.get("type") or "short_answer"),
        stem=str(question.get("stem") or ""),
        options=question.get("options") or [],
        answer=str(question.get("answer") or ""),
        explanation=str(question.get("explanation") or ""),
        source_quote=question.get("source_quote"),
    )
    grade = grade_question(graded, answer)
    feedback = grade.explanation or ("回答正确" if grade.correct else "回答不正确，请再试一次")
    return grade.correct, feedback, grade.credit, question.get("knowledge_point_id")


def submit_response(event: LearningEvent) -> BlockSubmitOut:
    detail = event.detail or {}
    return BlockSubmitOut(
        correct=event.correct, feedback=detail.get("feedback", "已记录，等待批改"),
        attempt_id=detail.get("attempt_id"), event_id=event.id,
        question_id=event.question_id,
    )


def existing_event(db: Session, key: str) -> LearningEvent | None:
    return db.scalar(select(LearningEvent).where(
        LearningEvent.user_id == get_settings().default_user_id,
        LearningEvent.idempotency_key == key,
    ))


@router.post("/learning/blocks/{block_id}/submit", response_model=BlockSubmitOut)
def submit_block(block_id: str, body: BlockSubmitIn, db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    block, course = owned_block(db, block_id)
    if body.idempotency_key:
        previous = existing_event(db, body.idempotency_key)
        if previous is not None:
            return submit_response(previous)
    question = match_question(block.questions, body.question_id)
    correct, feedback, score, knowledge_point_id = grade_block_answer(question, body.answer)
    attempt = BlockAttempt(
        block_id=block.id, user_id=user_id, question_id=body.question_id,
        answer=body.answer, correct=bool(correct), used_hint=body.used_hint,
        duration_ms=body.duration_ms,
    )
    db.add(attempt)
    db.flush()
    event = LearningEvent(
        user_id=user_id, subject_id=course.subject_id, kind="practice",
        knowledge_point_id=knowledge_point_id if (
            knowledge_point_id and db.get(KnowledgePoint, knowledge_point_id)
        ) else None,
        block_id=block.id, question_id=body.question_id, correct=correct,
        score=score, duration_ms=body.duration_ms,
        detail={
            "attempt_id": attempt.id, "answer": body.answer,
            "used_hint": body.used_hint, "feedback": feedback,
            "graded": correct is not None,
        },
        idempotency_key=body.idempotency_key,
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = existing_event(db, body.idempotency_key) if body.idempotency_key else None
        if previous is None:
            raise HTTPException(409, "提交冲突，请重试")
        return submit_response(previous)
    return submit_response(event)


# ---------------------------------------------------------------------------
# 学习事件（记录员）
# ---------------------------------------------------------------------------

@router.get("/learning/events", response_model=list[LearningEventOut])
def list_events(subject_id: str | None = None,
                limit: int = Query(50, ge=1, le=500),
                db: Session = Depends(get_db)):
    query = select(LearningEvent).where(
        LearningEvent.user_id == get_settings().default_user_id,
    )
    if subject_id is not None:
        query = query.where(LearningEvent.subject_id == subject_id)
    return list(db.scalars(query.order_by(
        LearningEvent.created_at.desc(), LearningEvent.id.desc(),
    ).limit(limit)))


@router.post("/learning/events", response_model=LearningEventOut)
def create_event(body: LearningEventIn, db: Session = Depends(get_db)):
    subject = owned(db, Subject, body.subject_id)
    if body.block_id is not None:
        owned_block(db, body.block_id)
    if body.knowledge_point_id is not None:
        owned(db, KnowledgePoint, body.knowledge_point_id)
    event = LearningEvent(
        user_id=get_settings().default_user_id, subject_id=subject.id,
        kind=body.kind, knowledge_point_id=body.knowledge_point_id,
        block_id=body.block_id, detail=body.detail or {},
        idempotency_key=None,
    )
    db.add(event)
    db.commit()
    return event
