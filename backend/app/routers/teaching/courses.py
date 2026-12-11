"""S2 课程接口：生成、CRUD、练习、进度与课程范围流式答疑。"""
import json
import logging
from contextlib import closing

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy.orm import Session

from ...db import get_db
from ...llm import LLMError
from ...models import Course
from .quizzes import quiz_out
from ...schemas import (
    CourseCompleteIn, CourseDetail, CourseExerciseIn, CourseExerciseOut, CourseGenerateIn, CourseLessonOut,
    CourseLessonPatch, CourseLessonState, CourseOut, CoursePatch, CourseProgress, CourseTutorIn,
    CourseStateIn, CourseTutorOut, OK,
)
from ...schemas.slope_transfer import SlopeTransferAttempt, SlopeTransferIn, SlopeTransferOut, SlopeTransferResult
from ...services.teaching import course_bootstrap, courses, lesson_refiner, slope_transfer
from ...services.platform import prompts
from ...services.agent import research
from ...services.platform.auth_context import current_user_id
from ...services.teaching.course_bootstrap import (
    AttachMaterialIn,
    AttachMaterialOut,
    CourseBootstrapIn,
    CourseBootstrapOut,
)
from ...services.teaching.exam_guard import guard, guard_output
from ...services.teaching.lesson_refiner import LessonRegenerateIn, MicroCheckGradeIn, MicroCheckGradeOut
from ...services.teaching.teaching_visualization import INTERACTIVE_ANIMATION_RULE
from ...services.materials.documents import owned

router = APIRouter(prefix="/courses", tags=["课程"])
logger = logging.getLogger(__name__)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class CourseGenerateRequest(CourseGenerateIn):
    title: str | None = Field(default=None, max_length=200)
    allow_reading_draft: bool = False


@router.post("/{course_id}/slope-transfer/start", response_model=SlopeTransferOut)
def start_slope_transfer(course_id: str, body: SlopeTransferIn, db: Session = Depends(get_db)):
    return slope_transfer.start(db, course_id, body.kind)


@router.post("/{course_id}/slope-transfer/attempt", response_model=SlopeTransferResult)
def submit_slope_transfer(course_id: str, body: SlopeTransferAttempt, db: Session = Depends(get_db)):
    return slope_transfer.submit(db, course_id, body)


@router.post("/generate", response_model=CourseDetail)
def generate_course(body: CourseGenerateRequest, db: Session = Depends(get_db)):
    course = courses.generate_course(db, body, title=body.title, allow_reading_draft=body.allow_reading_draft)
    return courses.course_detail(db, course)


@router.post("/bootstrap", response_model=CourseBootstrapOut)
def bootstrap_course(body: CourseBootstrapIn, db: Session = Depends(get_db)):
    return course_bootstrap.bootstrap_course(db, body)


@router.get("", response_model=list[CourseOut])
def list_courses(db: Session = Depends(get_db)):
    lesson_refiner.heal_unassigned_subjects(db, current_user_id())
    return courses.course_list(db)


@router.post("/heal-subjects", response_model=dict[str, int])
def heal_subjects(db: Session = Depends(get_db)):
    return lesson_refiner.heal_unassigned_subjects(db, current_user_id())


@router.get("/page")
def list_course_page(limit: int = Query(default=50, ge=1, le=200),
                     after: str | None = None, db: Session = Depends(get_db)):
    lesson_refiner.heal_unassigned_subjects(db, current_user_id())
    return courses.course_page(db, limit, after)


@router.get("/generation/{request_id}", response_model=CourseDetail)
def generation_result(request_id: str, db: Session = Depends(get_db)):
    course = courses._existing_course(db, current_user_id(), request_id)
    if course is None:
        raise HTTPException(404, "生成结果尚未确认，可使用原请求重试")
    return courses.course_detail(db, course)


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


@router.post("/{course_id}/regenerate", response_model=CourseDetail)
def regenerate_course(course_id: str, db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    guard(db)
    return lesson_refiner.regenerate_course_content(db, course)


@router.get("/{course_id}/progress", response_model=CourseProgress)
def get_progress(course_id: str, db: Session = Depends(get_db)):
    return courses.progress(db, owned(db, Course, course_id))


@router.patch("/{course_id}/lessons/{lesson_id}", response_model=CourseLessonOut)
def patch_lesson(course_id: str, lesson_id: str, body: CourseLessonPatch,
                 db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    return courses.update_lesson(db, course, courses.lesson_for(db, course, lesson_id), body)


@router.post("/{course_id}/lessons/{lesson_id}/regenerate", response_model=CourseLessonOut)
def regenerate_lesson(course_id: str, lesson_id: str, body: LessonRegenerateIn | None = None,
                      db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, lesson_id)
    guard(db)
    return lesson_refiner.regenerate_lesson_content(db, course, lesson, body or LessonRegenerateIn())


@router.post("/{course_id}/lessons/{lesson_id}/micro-check", response_model=MicroCheckGradeOut)
def grade_lesson_micro_check(
    course_id: str, lesson_id: str, body: MicroCheckGradeIn, db: Session = Depends(get_db),
):
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, lesson_id)
    return lesson_refiner.grade_lesson_micro_check(db, course, lesson, body)


@router.post(
    "/{course_id}/lessons/{lesson_id}/attach-material",
    response_model=AttachMaterialOut,
)
def attach_lesson_material(
    course_id: str,
    lesson_id: str,
    body: AttachMaterialIn,
    db: Session = Depends(get_db),
):
    return course_bootstrap.attach_lesson_material(db, course_id, lesson_id, body)


@router.post("/{course_id}/lessons/{lesson_id}/exercise", response_model=CourseExerciseOut)
def generate_exercise(course_id: str, lesson_id: str, body: CourseExerciseIn | None = None,
                      db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, lesson_id)
    quiz = courses.generate_exercise(db, course, lesson, regenerate=body.regenerate if body else False,
                                     expected_quiz_id=body.expected_quiz_id if body else None)
    current = courses.progress(db, course)
    return CourseExerciseOut(lesson_id=lesson.id, quiz_id=quiz.id, quiz=quiz_out(db, quiz),
                             stable_version=current.stable_version, progress=current)


@router.post("/{course_id}/lessons/{lesson_id}/start", response_model=CourseLessonState)
def start_lesson(course_id: str, lesson_id: str, body: CourseStateIn | None = None,
                 db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson, progress = courses.start_lesson(db, course, courses.lesson_for(db, course, lesson_id),
                                           body.expected_version if body else None)
    return CourseLessonState(lesson=courses.lesson_out(lesson, progress), progress=progress,
                             stable_version=progress.stable_version)


@router.post("/{course_id}/lessons/{lesson_id}/complete", response_model=CourseLessonState)
def complete_lesson(course_id: str, lesson_id: str, body: CourseCompleteIn | None = None,
                    db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson, progress = courses.complete_lesson(
        db, course, courses.lesson_for(db, course, lesson_id),
        body.score if body is not None else None,
        self_completed=body.self_completed if body else False,
        expected_version=body.expected_version if body else None,
    )
    return CourseLessonState(lesson=courses.lesson_out(lesson, progress), progress=progress,
                             stable_version=progress.stable_version)


@router.post("/{course_id}/lessons/{lesson_id}/master", response_model=CourseLessonState)
def master_lesson(course_id: str, lesson_id: str, db: Session = Depends(get_db)):
    course = owned(db, Course, course_id)
    lesson, progress = courses.complete_lesson(
        db, course, courses.lesson_for(db, course, lesson_id), None, mastered=True,
    )
    return CourseLessonState(lesson=courses.lesson_out(lesson, progress), progress=progress,
                             stable_version=progress.stable_version)


@router.post("/{course_id}/tutor")
def course_tutor(course_id: str, body: CourseTutorIn, request: Request,
                 db: Session = Depends(get_db)):
    """课程范围 tutor：复用研究助理的 SSE 事件与 tutor 提示词，注入课程+课时上下文。

    与聊天流式的区别：不创建/写入 chat_sessions、chat_messages，也不联网；
    事件序列保持一致：stage → delta → citations → meta → done，异常统一 error。
    """
    course = owned(db, Course, course_id)
    lesson = courses.lesson_for(db, course, body.lesson_id)
    lesson_id = lesson.id
    current = courses.progress(db, course)
    plan = research.Plan(
        session_id=None,
        question=body.question,
        document_ids=list(course.source_document_ids or []) or None,
        web_search="off",
        mode="tutor",
        extra_context=f"{INTERACTIVE_ANIMATION_RULE}\n{prompts.course_tutor_context(course, lesson)}",
    )
    db.commit()
    if not body.stream:
        # 非流式回退：同样走 tutor 编排与引用校验，一次性返回完整回答。
        with closing(research.run(db, plan)) as stages:
            for _ in stages:
                pass
        courses._detach_hits(db, plan.hits)
        db.commit()
        with closing(research.stream_answer(plan)) as answer:
            content = "".join(answer)
        if not content.strip():
            raise LLMError("模型返回了空内容，请重试")
        citations, web_citations = research.citations(plan, content)
        guard_output(db)
        return CourseTutorOut(stable_version=current.stable_version, progress=current,
                              lesson_id=lesson_id, answer=content, citations=citations,
                              web_citations=web_citations)
    bind = db.get_bind()

    def generate(stream_db):
        try:
            with closing(research.run(stream_db, plan)) as stages:
                for stage in stages:
                    guard_output(stream_db)
                    yield _sse("stage", stage)
            courses._detach_hits(stream_db, plan.hits)
            stream_db.commit()
            parts = []
            with closing(research.stream_answer(plan)) as answer:
                for delta in answer:
                    guard_output(stream_db)
                    parts.append(delta)
                    yield _sse("delta", {"text": delta})
            content = "".join(parts)
            if not content.strip():
                raise LLMError("模型返回了空内容，请重试")
            citations, web_citations = research.citations(plan, content)
            yield _sse("citations", {"citations": citations, "web_citations": web_citations})
            yield _sse("meta", {**research.meta(plan), "stable_version": current.stable_version,
                                "progress": current.model_dump(mode="json")})
            yield _sse("done", {"lesson_id": lesson_id, "stable_version": current.stable_version,
                                "progress": current.model_dump(mode="json")})
        except Exception as exc:
            stream_db.rollback()
            logger.exception("课程答疑流式回答失败")
            detail = str(exc) if isinstance(exc, LLMError) and str(exc) else "课程答疑失败，请稍后重试"
            yield _sse("error", {"detail": detail})

    def events():
        # FastAPI 依赖在响应开始前退出，流必须持有自己的数据库会话。
        with Session(bind, expire_on_commit=False) as stream_db:
            with closing(generate(stream_db)) as output:
                yield from output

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
