"""T40 学习闭环 MVP：助教人设卡片、讲义块、作答事件与学习档案。

记录员约定：`block_attempts` 与 `learning_events` 在同一事务写入；提交带
`idempotency_key` 时重复请求直接返回已有事件，不重复计分。

T41 增加两位“老师”：归纳师把一次学习整理成待确认知识点草稿，
学情师按天/周给出学习小结。
"""
import hashlib
import json
import re as re
from dataclasses import dataclass as dataclass
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...models import (
    ASSISTANT_STYLE_DEFAULT, BlockAttempt, Course, KnowledgeDraft, KnowledgePoint, LectureBlock,
    LearningEvent, Subject, SubjectAssistant as SubjectAssistant, now,
)
from ..materials.subjects import subject_out
from ...schemas import (
    AssistantIn, AssistantOut, BlockSubmitIn, BlockSubmitOut, BlockTeachIn, BlockTeachOut,
    CheckpointAnswerIn, CheckpointAnswerOut, DailyInsightOut,
    TeachingDepth, TeachingStyle,
    LearningBlockSummary, LearningDraftDecisionOut, LearningDraftDetail, LearningDraftOut, LearningEventIn,
    LearningEventOut, LearningEventsOut, LearningProgress, LearningStartOut, LearningSummarizeIn,
    LearningSummarizeOut, LectureBlockOut, WeeklyInsightOut,
)
from ...services.teaching import adaptive, teaching
from ...services.platform import idempotency
from ...services.knowledge import insights, learning_report, summarizer
from ...services.platform.auth_context import current_user_id
from ...services.teaching.courses import (
    compute_progress, course_lessons, course_out, lesson_for, lesson_out, next_lesson, require_ready,
    scoped_lesson_blocks,
)
from ...services.materials.documents import owned
from ...services.knowledge.knowledge_evidence import record_learning_event
from ...services.knowledge.profile import read_profile
from ...services.teaching.quiz import grade_question as grade_question
from ...services.materials.search import event_detail_match

# 保留原路由模块的辅助函数导入路径。
from ...services.teaching.learning_helpers import (
    BLOCK_CHAR_LIMIT as BLOCK_CHAR_LIMIT,
    HEADING_PATTERN as HEADING_PATTERN,
    TITLE_PATTERN as TITLE_PATTERN,
    Graded,
    assistant_out, assistant_payload, assistant_row, course_assistant, existing_event,
    following_block, grade_block_answer, match_question, owned_block as _owned_course_block,
    lesson_blocks as lesson_blocks,
    split_lecture, split_sections as split_sections, submit_response,
)

# 维持 Graded 的原有类型路径，供类型检查与序列化使用。
Graded.__module__ = __name__

router = APIRouter(tags=["学习闭环"])


@router.get("/learning/suggest")
def get_learning_suggestion(db: Session = Depends(get_db)):
    from ...services.teaching.learning_suggest import suggest_learning

    return {"suggestion": suggest_learning(db, current_user_id())}


@router.get("/learning/insights/weekly-report")
def get_weekly_report(subject_id: str | None = None, db: Session = Depends(get_db)):
    return insights.weekly_report(db, subject_id)


@router.get("/learning/report")
def get_learning_report(subject_id: str = Query(..., min_length=1),
                        since: str | None = None, until: str | None = None,
                        db: Session = Depends(get_db)):
    subject = owned(db, Subject, subject_id)
    start, end = learning_report.report_range(since, until)
    return learning_report.build_report(db, subject, start, end)


@router.get("/learning/report.pdf")
def export_learning_report_pdf(subject_id: str = Query(..., min_length=1),
                               since: str | None = None, until: str | None = None,
                               db: Session = Depends(get_db)):
    report = get_learning_report(subject_id, since, until, db)
    html = learning_report.render_report_html(report["markdown"])
    pdf = learning_report.render_report_pdf(html)
    extension = "pdf" if pdf is not None else "html"
    filename = report["filename"].removesuffix(".md") + f".{extension}"
    headers = {
        "Content-Disposition": f"attachment; filename=learning-report.{extension}; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
    if pdf is None:
        headers["X-Export-Fallback"] = "html"
    return Response(content=pdf if pdf is not None else html,
                    media_type="application/pdf" if pdf is not None else "text/html",
                    headers=headers)


# ---------------------------------------------------------------------------
# 助教人设卡片
# ---------------------------------------------------------------------------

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


def owned_block(db, block_id):
    block, course = _owned_course_block(db, block_id)
    require_ready(lesson_for(db, course, block.lesson_id))
    return block, course


@router.post("/courses/{course_id}/lessons/{lesson_id}/blocks",
             response_model=list[LectureBlockOut])
def create_blocks(course_id: str, lesson_id: str, db: Session = Depends(get_db)):
    """生成课时讲义块；同一课时已生成时直接返回已有块（幂等）。"""
    course = owned(db, Course, course_id)
    lesson = lesson_for(db, course, lesson_id)
    require_ready(lesson)
    existing = scoped_lesson_blocks(db, course, lesson)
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
        existing = scoped_lesson_blocks(db, course, lesson)
        if not existing:
            raise HTTPException(409, "讲义块生成冲突，请重试")
        return existing
    return scoped_lesson_blocks(db, course, lesson)


@router.get("/learning/blocks/{block_id}", response_model=LectureBlockOut)
def get_block(block_id: str, db: Session = Depends(get_db)):
    block, _course = owned_block(db, block_id)
    return block


@router.post("/learning/blocks/{block_id}/teach", response_model=BlockTeachOut)
def teach_block(block_id: str, body: BlockTeachIn | None = None,
                depth: TeachingDepth = "auto", style: TeachingStyle = "default",
                db: Session = Depends(get_db)):
    """主讲教练讲解 + 配套题；难度按学科最近学情自适应，结果缓存在块上。"""
    block, course = owned_block(db, block_id)
    assistant = course_assistant(db, course, create=True)
    plan = adaptive.plan_for_block(db, block)
    return teaching.generate_block_teaching(
        db, block, assistant, read_profile(db), plan=plan,
        depth=body.depth if body is not None else depth,
        style=body.style if body is not None else style,
    )


@router.post("/learning/blocks/{block_id}/checkpoint/answer", response_model=CheckpointAnswerOut)
def answer_checkpoint(block_id: str, body: CheckpointAnswerIn, db: Session = Depends(get_db)):
    block, course = owned_block(db, block_id)
    user_id = current_user_id()
    # 长度固定并隔离用户、块和检查点，复用数据库唯一键处理并发重试。
    key_data = json.dumps([user_id, block.id, body.checkpoint_id, body.answer], ensure_ascii=False)
    key = "checkpoint:" + hashlib.sha256(key_data.encode("utf-8")).hexdigest()
    previous = existing_event(db, key)
    if previous is not None:
        return previous.detail["result"]
    checkpoints = teaching.teaching_metadata(block).get("checkpoints", [])
    checkpoint = match_question(checkpoints, body.checkpoint_id)
    if checkpoint is None:
        # 另一标签页可能切换过讲法，仍按提交时对应版本的正文与参考要点判定。
        for variant in teaching.teaching_variants(block).values():
            variant_block = SimpleNamespace(teaching_md=variant["lecture_md"], questions=variant["questions"])
            variant_checkpoints = teaching.teaching_metadata(variant_block).get("checkpoints", [])
            checkpoint = match_question(variant_checkpoints, body.checkpoint_id)
            if checkpoint is not None:
                block = SimpleNamespace(id=block.id, teaching_md=variant["lecture_md"])
                checkpoints = variant_checkpoints
                break
    if checkpoint is None:
        raise HTTPException(404, "未找到指定检查点")
    result = teaching.grade_checkpoint(block, checkpoint, body.answer)
    index = checkpoints.index(checkpoint)
    result["next_checkpoint"] = (
        teaching.checkpoint_out(checkpoints[index + 1])
        if result["correct"] and index + 1 < len(checkpoints) else None
    )
    event = LearningEvent(
        user_id=user_id, subject_id=course.subject_id, block_id=block.id, kind="check",
        question_id=checkpoint["id"], correct=result["correct"],
        score=1.0 if result["correct"] else 0.0,
        detail={"checkpoint_id": checkpoint["id"], "answer": body.answer, "result": result},
        idempotency_key=key,
    )
    db.add(event)
    try:
        record_learning_event(db, event)
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = existing_event(db, key)
        if previous is None:
            raise HTTPException(409, "检查点提交冲突，请重试")
        return previous.detail["result"]
    return result


# ---------------------------------------------------------------------------
# 开始学习：按学科取最近课程与当前课时，返回块清单与进度
# ---------------------------------------------------------------------------

@router.get("/learning/start", response_model=LearningStartOut)
def start_learning(subject_id: str = Query(..., min_length=1),
                   course_id: str | None = None, lesson_id: str | None = None,
                   db: Session = Depends(get_db)):
    """学科 → 最近课程 → 当前课时（优先进行中，否则第一课未开始）。

    该学科还没有课程、或课程还没有课时都返回 404，由前端引导先生成课程。
    """
    subject = owned(db, Subject, subject_id)
    query = select(Course).where(
        Course.subject_id == subject.id, Course.user_id == subject.user_id,
    )
    if course_id is not None:
        query = query.where(Course.id == course_id)
    course = db.scalar(query.order_by(Course.created_at.desc(), Course.id.desc()).limit(1))
    if course is None:
        raise HTTPException(404, "该学科还没有课程，请先生成课程")
    lessons = course_lessons(db, course)
    if not lessons:
        raise HTTPException(404, "该课程还没有课时，请先补全课时内容")
    if lesson_id is not None:
        lesson = lesson_for(db, course, lesson_id)
    else:
        lesson = next_lesson(lessons) or next((row for row in lessons if row.gen_status == "ready"), lessons[0])
    require_ready(lesson)
    current = compute_progress(course, lessons)
    # 难度按学科取数一次，当前课时内所有块共用同一建议难度。
    plan = adaptive.plan_for_subject(db, subject.id, subject.user_id)
    return LearningStartOut(
        subject=subject_out(db, subject),
        course=course_out(db, course, lessons),
        lesson=lesson_out(lesson, current),
        assistant=assistant_payload(subject.id, assistant_row(db, subject, create=False)),
        blocks=[LearningBlockSummary(
            id=item.id, title=item.title, order_index=item.order_index,
            has_teaching=teaching.has_teaching(item), difficulty=plan.difficulty,
        ) for item in scoped_lesson_blocks(db, course, lesson)],
        difficulty=plan.difficulty,
        progress=LearningProgress(
            done=sum(1 for item in lessons if item.status == "completed"),
            total=len(lessons),
        ),
    )


# ---------------------------------------------------------------------------
# 作答与判分
# ---------------------------------------------------------------------------

@router.post("/learning/blocks/{block_id}/submit", response_model=BlockSubmitOut)
def submit_block(block_id: str, body: BlockSubmitIn, db: Session = Depends(get_db),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    if not get_settings().r7_plan_enabled and body.plan_context is None and idempotency_key is None:
        result = _submit_block(block_id, body, db)
        db.commit()
        return result
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    return idempotency.execute(db, "block_submit:" + block_id, key, body.model_dump(),
                               lambda: _submit_block(block_id, body, db))


def _submit_block(block_id, body, db):
    user_id = current_user_id()
    block, course = owned_block(db, block_id)
    scoped_key = idempotency.event_key(user_id, body.idempotency_key)
    if scoped_key:
        previous = existing_event(db, scoped_key)
        if previous is not None:
            return submit_response(previous)
    from ...services.teaching.plan_execution import validate_plan_context
    validate_plan_context(db, user_id=user_id, plan_context=body.plan_context,
                          action_kind="lesson", ref_id=block_id, question_key=body.question_id)
    question = match_question(block.questions, body.question_id)
    if question is None:
        for variant in teaching.teaching_variants(block).values():
            question = match_question(variant["questions"], body.question_id)
            if question is not None:
                break
    graded = grade_block_answer(question, body.answer, block=block, used_hint=body.used_hint)
    remedy = teaching.classify_remedy(question, body.answer, graded.correct)
    following = following_block(db, block) if question is not None else None
    if following is not None and following.course_id != course.id:
        following = None
    attempt = BlockAttempt(
        block_id=block.id, user_id=user_id, question_id=body.question_id,
        answer=body.answer, correct=bool(graded.correct), used_hint=body.used_hint,
        duration_ms=body.duration_ms, created_at=now(),
    )
    db.add(attempt)
    db.flush()
    knowledge_point_id = (question or {}).get("knowledge_point_id")
    event = LearningEvent(
        user_id=user_id, subject_id=course.subject_id, kind="practice",
        knowledge_point_id=knowledge_point_id if (
            knowledge_point_id and db.get(KnowledgePoint, knowledge_point_id)
        ) else None,
        block_id=block.id, question_id=body.question_id, correct=graded.correct,
        score=graded.score, duration_ms=body.duration_ms, created_at=now(),
        detail={
            "attempt_id": attempt.id, "answer": body.answer,
            "used_hint": body.used_hint, "used_answer": body.used_answer,
            "feedback": graded.feedback,
            "explanation": graded.explanation, "reason": graded.reason,
            "pitfall": graded.pitfall,
            "next_block_id": following.id if following is not None else None,
            "graded": graded.correct is not None,
            "remedy": remedy,
        },
        idempotency_key=scoped_key,
    )
    db.add(event)
    try:
        record_learning_event(db, event)
        if graded.correct is False:
            # T41：块题只有已判错才进三态；未批改（correct=None）不造错题。
            from ...services.review.mistake_states import record_wrong_answer
            record_wrong_answer(
                db, user_id=user_id, kind="learning_event", ref_id=event.id,
                block_id=block.id, question_key=body.question_id,
                answer=body.answer, graded=True, correct=False,
                independent=not body.used_hint and not body.used_answer,
                point_ids=[knowledge_point_id] if (
                    knowledge_point_id and db.get(KnowledgePoint, knowledge_point_id)) else [],
                subject_id=course.subject_id, occurred_at=event.created_at,
                source="block", reference_answer=str((question or {}).get("answer") or ""),
                explanation=str((question or {}).get("explanation") or ""),
            )
        db.flush()
    except IntegrityError:
        db.rollback()
        previous = existing_event(db, scoped_key) if scoped_key else None
        if previous is None:
            raise HTTPException(409, "提交冲突，请重试")
        return submit_response(previous)
    return submit_response(event)


# ---------------------------------------------------------------------------
# 学习事件（记录员）
# ---------------------------------------------------------------------------

@router.get("/learning/events", response_model=LearningEventsOut)
def list_events(subject_id: str | None = None,
                limit: int = Query(50, ge=1, le=500),
                since: date | None = None, until: date | None = None,
                kind: list[str] | None = Query(None),
                knowledge_point_id: str | None = None, q: str | None = None,
                offset: int = Query(0, ge=0),
                db: Session = Depends(get_db)):
    if since and until and since > until:
        raise HTTPException(400, "开始日期不能晚于结束日期")
    query = select(LearningEvent).where(LearningEvent.user_id == current_user_id())
    if subject_id is not None:
        query = query.where(LearningEvent.subject_id == subject_id)
    # Calendar dates use the same Beijing learning day as daily insights.
    if since is not None:
        start, _ = insights.day_bounds(since.isoformat())
        query = query.where(LearningEvent.created_at >= start)
    if until is not None:
        start, _ = insights.day_bounds(until.isoformat())
        query = query.where(LearningEvent.created_at < start + timedelta(days=1))
    if kind is not None:
        kinds = {value.strip() for item in kind for value in item.split(",") if value.strip()}
        if not kinds or kinds - {"note", "summary", "practice", "lecture", "chat"}:
            raise HTTPException(400, "学习记录类型无效")
        query = query.where(LearningEvent.kind.in_(kinds))
    if knowledge_point_id is not None:
        query = query.where(LearningEvent.knowledge_point_id == knowledge_point_id)
    if q and q.strip():
        query = query.where(event_detail_match(q.strip()))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = list(db.scalars(query.order_by(
        LearningEvent.created_at.desc(), LearningEvent.id.desc(),
    ).offset(offset).limit(limit)))
    return LearningEventsOut(items=[LearningEventOut.model_validate(item) for item in items], total=total)


class LearningSessionEventIn(LearningEventIn):
    kind: Literal["note", "summary", "lecture"]


@router.post("/learning/events", response_model=LearningEventOut)
def create_event(body: LearningSessionEventIn, db: Session = Depends(get_db),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    return idempotency.execute(db, "learning_event", key, body.model_dump(), lambda: _create_event(body, db))


def _create_event(body, db):
    if body.detail.get("event_type") in {"mistake_transition", "answer_revealed"}:
        raise HTTPException(422, detail={"code": "ACTION_MISMATCH", "message": "该事件类型仅由事实服务写入"})
    subject = owned(db, Subject, body.subject_id)
    if body.block_id is not None:
        _, course = owned_block(db, body.block_id)
        if course.engine_version == 4 and course.subject_id != subject.id:
            raise HTTPException(404, "未找到指定记录")
    if body.knowledge_point_id is not None:
        owned(db, KnowledgePoint, body.knowledge_point_id)
    from ...services.teaching.plan_execution import validate_plan_context
    user_id = current_user_id()
    validate_plan_context(db, user_id=user_id, plan_context=body.plan_context,
                          action_kind="lesson", ref_id=body.block_id)
    event = LearningEvent(
        user_id=user_id, subject_id=subject.id,
        kind=body.kind, knowledge_point_id=body.knowledge_point_id,
        block_id=body.block_id, detail=body.detail or {},
        idempotency_key=idempotency.event_key(user_id, body.idempotency_key), created_at=now(),
    )
    db.add(event)
    record_learning_event(db, event)
    db.flush()
    result = LearningEventOut.model_validate(event)
    result.attempt_ref = {"kind": "learning_event", "id": event.id, "question_key": event.question_id}
    return result


# ---------------------------------------------------------------------------
# 归纳师：把一次学习整理成待确认的知识点草稿
# ---------------------------------------------------------------------------

class AutoSummarizeIn(LearningSummarizeIn):
    auto: bool = False


class SummarizedDraft(LearningDraftOut):
    status: Literal["draft", "confirmed", "rejected"]


class AutoSummarizeOut(LearningSummarizeOut):
    drafts: list[SummarizedDraft]


class ConfirmAllDraftsIn(BaseModel):
    subject_id: str = Field(min_length=1)


@router.post("/learning/summarize", response_model=AutoSummarizeOut)
def summarize_learning(body: AutoSummarizeIn, db: Session = Depends(get_db),
                       auto: bool = Query(False)):
    """同一 subject + since（分钟粒度）重复调用返回同一批草稿，不重复生成。"""
    return summarizer.summarize_session(db, body.subject_id, body.since,
                                        auto=body.auto or auto)


@router.get("/learning/drafts", response_model=list[LearningDraftDetail])
def list_learning_drafts(subject_id: str = Query(..., min_length=1),
                         db: Session = Depends(get_db),
                         status: Literal["draft", "confirmed", "rejected"] = "draft"):
    return summarizer.list_drafts(db, subject_id, status)


@router.post("/learning/drafts/confirm-all")
def confirm_all_learning_drafts(body: ConfirmAllDraftsIn, db: Session = Depends(get_db)):
    return {"confirmed": summarizer.confirm_all_drafts(db, body.subject_id)}


@router.post("/learning/drafts/{draft_id}/confirm", response_model=LearningDraftDecisionOut)
def confirm_learning_draft(draft_id: str, db: Session = Depends(get_db)):
    """确认草稿并创建知识点；重复确认返回同一知识点，不重复创建。"""
    draft = owned(db, KnowledgeDraft, draft_id)
    point, created = summarizer.confirm_draft(db, draft)
    return LearningDraftDecisionOut(
        draft_id=draft.id, status=draft.status, knowledge_point_id=point.id,
        created=created,
    )


@router.post("/learning/drafts/{draft_id}/reject", response_model=LearningDraftDecisionOut)
def reject_learning_draft(draft_id: str, db: Session = Depends(get_db)):
    draft = owned(db, KnowledgeDraft, draft_id)
    summarizer.reject_draft(db, draft)
    return LearningDraftDecisionOut(draft_id=draft.id, status=draft.status)


# ---------------------------------------------------------------------------
# 学情师：按天/周的学习小结
# ---------------------------------------------------------------------------

@router.get("/learning/insights/daily", response_model=DailyInsightOut)
def daily_insight(subject_id: str = Query(..., min_length=1),
                  day: date | None = Query(None), db: Session = Depends(get_db)):
    return insights.daily_summary(db, subject_id, day)


@router.get("/learning/insights/weekly", response_model=WeeklyInsightOut)
def weekly_insight(subject_id: str = Query(..., min_length=1),
                   db: Session = Depends(get_db)):
    return insights.weekly_summary(db, subject_id)
