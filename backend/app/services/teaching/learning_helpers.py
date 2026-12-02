"""学习路由共用的人设、讲义块和作答处理。"""
import re
from dataclasses import dataclass
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models import ASSISTANT_STYLE_DEFAULT, Course, LectureBlock, LearningEvent, Subject, SubjectAssistant
from ...schemas import AssistantOut, BlockSubmitOut
from . import teaching
from ..platform.auth_context import current_user_id
from .quiz import grade_question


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


def assistant_payload(subject_id: str, row: SubjectAssistant | None) -> AssistantOut:
    """没有配置行时返回默认人设，GET 类接口不为了读设置而写库。"""
    if row is not None:
        return assistant_out(row)
    return AssistantOut(subject_id=subject_id, persona="", style=dict(ASSISTANT_STYLE_DEFAULT),
                        contract="", version=1, updated_at=None)


def course_assistant(db: Session, course: Course, *, create: bool):
    """课程所属学科的助教人设；课程没有学科时回落到默认人设。"""
    subject = db.scalar(select(Subject).where(
        Subject.id == course.subject_id, Subject.user_id == course.user_id,
    )) if course.subject_id else None
    if subject is None:
        return SimpleNamespace(persona="", style={}, contract="")
    row = assistant_row(db, subject, create=create)
    return row if row is not None else SimpleNamespace(persona="", style={}, contract="")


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


# ---------------------------------------------------------------------------
# 讲义块生成与读取
# ---------------------------------------------------------------------------

BLOCK_CHAR_LIMIT = 800
HEADING_PATTERN = re.compile(r"^(#{2,3})\s+(.+?)\s*#*\s*$")
TITLE_PATTERN = re.compile(r"^#\s+")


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
        Course.user_id == current_user_id(),
    )).first()
    if row is None:
        raise HTTPException(404, "未找到指定记录")
    return row[0], row[1]


def lesson_blocks(db: Session, lesson_id: str) -> list[LectureBlock]:
    return list(db.scalars(select(LectureBlock).where(
        LectureBlock.lesson_id == lesson_id,
    ).order_by(LectureBlock.order_index, LectureBlock.created_at, LectureBlock.id)))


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


@dataclass
class Graded:
    """一次判分的完整结果；讲解题带判分依据，旧版题目保持原有反馈。"""

    correct: bool | None
    score: float | None
    feedback: str
    explanation: str = ""
    reason: str | None = None
    pitfall: str | None = None


def grade_block_answer(question: dict | None, answer: str, *, block: LectureBlock | None = None,
                       used_hint: bool = False) -> Graded:
    """命中块内题目时复用既有判分；难度与提示使用情况只影响讲解题反馈措辞。"""
    if question is None:
        return Graded(None, None, "已记录，等待批改")
    if teaching.is_teaching_question(question):
        grade = teaching.grade_teaching_question(question, answer)
        return Graded(
            grade.correct, grade.credit,
            teaching.teaching_feedback(
                question, grade, difficulty=question.get("difficulty"),
                block_title=(getattr(block, "title", "") or ""), used_hint=used_hint,
            ),
            teaching.teaching_explanation(question, grade),
            question.get("reason"), question.get("pitfall"),
        )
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
    return Graded(grade.correct, grade.credit, feedback,
                  str(question.get("explanation") or ""),
                  question.get("reason"), question.get("pitfall"))


def following_block(db: Session, block: LectureBlock) -> LectureBlock | None:
    """同课时下一块；最后一块返回 None，前端据此收束或回到课时列表。"""
    return db.scalar(select(LectureBlock).where(
        LectureBlock.lesson_id == block.lesson_id,
        LectureBlock.order_index > block.order_index,
    ).order_by(LectureBlock.order_index, LectureBlock.id).limit(1))


def submit_response(event: LearningEvent) -> BlockSubmitOut:
    detail = event.detail or {}
    return BlockSubmitOut(
        correct=event.correct, feedback=detail.get("feedback", "已记录，等待批改"),
        attempt_id=detail.get("attempt_id"), event_id=event.id,
        attempt_ref={"kind": "learning_event", "id": event.id, "question_key": event.question_id},
        question_id=event.question_id,
        explanation=detail.get("explanation") or "",
        reason=detail.get("reason"), pitfall=detail.get("pitfall"),
        next_block_id=detail.get("next_block_id"),
        remedy=detail.get("remedy") or teaching.classify_remedy(None, "", event.correct),
    )


def existing_event(db: Session, key: str) -> LearningEvent | None:
    return db.scalar(select(LearningEvent).where(
        LearningEvent.user_id == current_user_id(),
        LearningEvent.idempotency_key == key,
    ))
