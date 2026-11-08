"""S2 课程接口：生成、CRUD、练习、进度与课程范围流式答疑。"""
import json
import logging
from contextlib import closing

import anyio
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .db import get_db
from .llm import LLMError
from .models import Course
from .router_quizzes import quiz_out
from .schemas import (
    CourseCompleteIn, CourseDetail, CourseExerciseOut, CourseGenerateIn, CourseLessonOut,
    CourseLessonPatch, CourseLessonState, CourseOut, CoursePatch, CourseProgress, CourseTutorIn,
    CourseTutorOut, OK,
)
from .services import courses, prompts, research
from .services.documents import owned

router = APIRouter(prefix="/courses", tags=["课程"])
logger = logging.getLogger(__name__)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/generate", response_model=CourseDetail)
def generate_course(body: CourseGenerateIn, db: Session = Depends(get_db)):
    return courses.course_detail(db, courses.generate_course(db, body))


@router.get("", response_model=list[CourseOut])
def list_courses(db: Session = Depends(get_db)):
    return courses.course_list(db)


@router.get("/{course_id}", response_model=CourseDetail)
def get_course(course_id: str, db: Session = Depends(get_db)):
    return courses.course_detail(db, owned(db, Course, course_id))


@router.patch("/{course_id}", response_model=CourseOut)
def patch_course(course_id: str, body: CoursePatch, db: Session = Depends(get_db)):
    return courses.update_course(db, owned(db, Course, course_id), body)


@router.delete("/{course_id}", response_model=OK)
def delete_course(course_id: str, db: Session = Depends(get_db)):
    courses.delete_course(db, owned(db, Course, course_id))
    return OK()


@router.get("/{course_id}/progress", response_model=CourseProgress)
def get_progress(course_id: str, db: Session = Depends(get_db)):
    return courses.progress(db, owned(db, Course, course_id))


@router.patch("/{course_id}/lessons/{lesson_id}", response_model=CourseLessonOut)
def patch_lesson(course_id: str, lesson_id: str, body: CourseLessonPatch,
                 db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    return courses.update_lesson(db, course, courses.lesson_for(db, course, lesson_id), body)


@router.post("/{course_id}/lessons/{lesson_id}/exercise", response_model=CourseExerciseOut)
def generate_exercise(course_id: str, lesson_id: str, db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, lesson_id)
    quiz = courses.generate_exercise(db, course, lesson)
    return CourseExerciseOut(lesson_id=lesson.id, quiz_id=quiz.id, quiz=quiz_out(db, quiz))


@router.post("/{course_id}/lessons/{lesson_id}/start", response_model=CourseLessonState)
def start_lesson(course_id: str, lesson_id: str, db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson, progress = courses.start_lesson(db, course, courses.lesson_for(db, course, lesson_id))
    return CourseLessonState(lesson=CourseLessonOut.model_validate(lesson), progress=progress)


@router.post("/{course_id}/lessons/{lesson_id}/complete", response_model=CourseLessonState)
def complete_lesson(course_id: str, lesson_id: str, body: CourseCompleteIn | None = None,
                    db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson, progress = courses.complete_lesson(
        db, course, courses.lesson_for(db, course, lesson_id),
        body.score if body is not None else None,
    )
    return CourseLessonState(lesson=CourseLessonOut.model_validate(lesson), progress=progress)


@router.post("/{course_id}/tutor")
def course_tutor(course_id: str, body: CourseTutorIn, request: Request,
                 db: Session = Depends(get_db)):
    """课程范围 tutor：复用研究助理的 SSE 事件与 tutor 提示词，注入课程+课时上下文。

    与聊天流式的区别：不创建/写入 chat_sessions、chat_messages，也不联网；
    事件序列保持一致：stage → delta → citations → meta → done，异常统一 error。
    """
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, body.lesson_id)
    plan = research.Plan(
        session_id=None,
        question=body.question,
        document_ids=list(course.source_document_ids or []) or None,
        web_search="off",
        mode="tutor",
        extra_context=prompts.course_tutor_context(course, lesson),
    )
    if not body.stream:
        # 非流式回退：同样走 tutor 编排与引用校验，一次性返回完整回答。
        with closing(research.run(db, plan)) as stages:
            for _ in stages:
                pass
        with closing(research.stream_answer(plan)) as answer:
            content = "".join(answer)
        if not content.strip():
            raise LLMError("模型返回了空内容，请重试")
        citations, web_citations = research.citations(plan, content)
        return CourseTutorOut(lesson_id=lesson.id, answer=content, citations=citations,
                              web_citations=web_citations)
    bind = db.get_bind()
    lesson_id = lesson.id

    def generate(stream_db):
        try:
            with closing(research.run(stream_db, plan)) as stages:
                for stage in stages:
                    yield _sse("stage", stage)
            parts = []
            with closing(research.stream_answer(plan)) as answer:
                for delta in answer:
                    parts.append(delta)
                    yield _sse("delta", {"text": delta})
            content = "".join(parts)
            if not content.strip():
                raise LLMError("模型返回了空内容，请重试")
            citations, web_citations = research.citations(plan, content)
            yield _sse("citations", {"citations": citations, "web_citations": web_citations})
            yield _sse("meta", research.meta(plan))
            yield _sse("done", {"lesson_id": lesson_id})
        except Exception as exc:
            stream_db.rollback()
            logger.exception("课程答疑流式回答失败")
            detail = str(exc) if isinstance(exc, LLMError) and str(exc) else "课程答疑失败，请稍后重试"
            yield _sse("error", {"detail": detail})

    def events():
        # FastAPI 依赖在响应开始前退出，流必须持有自己的数据库会话。
        with Session(bind, expire_on_commit=False) as stream_db:
            yield from generate(stream_db)

    async def connected_events():
        iterator = events()
        end = object()
        try:
            while not await request.is_disconnected():
                event = await anyio.to_thread.run_sync(next, iterator, end)
                await anyio.lowlevel.checkpoint()
                if event is end or await request.is_disconnected():
                    break
                yield event
        finally:
            # 等待当前同步步骤退出后再关闭，避免跨线程关闭正在运行的生成器。
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(iterator.close)

    return StreamingResponse(
        connected_events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
