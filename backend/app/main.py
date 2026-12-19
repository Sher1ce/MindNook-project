"""FastAPI application entry and lifespan loop.

`create_app()` registers the API and mounts the built frontend. The
`lifespan()` hook initializes SQLite, recovers persistent jobs, and stops
the recovery loop on shutdown.
"""

from contextlib import asynccontextmanager, suppress
import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException

from . import db
from .config import BUNDLE_DIR, get_settings
from .llm import LLMError, LLMNotConfigured
from .routers.automation import router as automation_router
from .routers.knowledge.cards import router as cards
from .routers.agent.runs import router as runs_router
from .routers.agent.ai import router as ai
from .routers.teaching.analogies import router as analogies
from .routers.system.auth import router as auth
from .routers.agent.chat import router as chat
from .routers.review.checkin import router as checkin
from .routers.system.data import router as data_portability
from .routers.system.feedback import router as feedback
from .routers.materials.documents import router as documents
from .routers.materials.ocr import router as ocr
from .routers.teaching.quizzes import router as quizzes
from .routers.teaching.quizzes import variants_router as variants
from .routers.system.quotes import router as quotes
from .routers.review.review import router as review
from .routers.materials.search import router as search
from .routers.system.system import router as system
from .routers.materials.subjects import router as subjects
from .routers.materials.categories import router as categories
from .routers.materials.curation import router as curation
from .routers.knowledge.knowledge import router as knowledge
from .routers.knowledge.mastery import router as mastery
from .routers.review.mistakes import router as mistakes
from .routers.teaching.good_questions import router as good_questions
from .routers.review.cram import router as cram
from .routers.review.words import router as words
from .routers.review.word_plan import router as word_plan
from .routers.teaching.writing import router as writing
from .routers.materials.chapters import router as chapters
from .routers.materials.classify import router as classify
from .routers.teaching.questions import router as questions
from .routers.materials.archive import router as archive
from .routers.materials.packs import router as packs
from .routers.agent.research import router as research
from .routers.knowledge.profile import router as profile
from .routers.review.today import router as today
from .routers.materials.papers import router as papers
from .routers.teaching.courses import router as courses
from .routers.teaching.learning import router as learning
from .routers.teaching.learning_plan import router as learning_plan
from .routers.teaching.teaching_session import router as teaching_sessions
from .routers.review.retention import router as retention
from .routers.knowledge.notes import router as notes
from .routers.knowledge.memory import router as memories
from .routers.wisdom.wisdom import router as wisdom
from .routers.agent.workspace import router as workspace
from .services.agent.websearch import SearchError, SearchNotConfigured
from .services.platform.limits import ResourceLimitError
from .services.platform.auth_service import AuthMiddleware
from .services.platform.license_guard import TrialLicense, load_trial_license
from .services.teaching.course_generation import CourseGenerationTimeout
from .request_limits import UploadBudgetMiddleware

logger = logging.getLogger(__name__)

# These GET routes can persist data even though the method is normally read-only.
TRIAL_MUTATING_GET_PATHS = re.compile(
    r"/api/(?:ai/assistant/hints|subjects/[^/]+/assistant|"
    r"quizzes/[^/]+/attempts/[^/]+/answers|words/plan)"
)


class TrialGuardMiddleware:
    def __init__(self, app, trial: TrialLicense):
        self.app = app
        self.trial = trial

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope["path"]
            method = scope["method"]
            if (path.startswith("/api/") and not path.startswith("/api/system/")
                    and method != "OPTIONS"
                    and (method not in {"GET", "HEAD"} or TRIAL_MUTATING_GET_PATHS.fullmatch(path))
                    and self.trial.is_expired()):
                await JSONResponse(
                    {"detail": "内测试用期已到期，请联系作者更新授权"}, status_code=403,
                )(scope, receive, send)
                return
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    from .services.materials import archive as archive_service
    from .services.materials import curation as curation_service, curation_queue
    from .services.materials import document_ingest
    from .services.teaching.course_lesson_jobs import worker_loop
    document_ingest.set_background_index_paused(False)
    document_ingest.recover_processing_documents()
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="persistent-jobs") as recovery:
        curation_queue.set_scheduler(recovery.submit)
        for job_id in archive_service.recover_jobs():
            recovery.submit(archive_service.run_job, job_id)
        for job_id in curation_service.recover_jobs():
            curation_queue.submit_job(job_id)
        curation_recovery = asyncio.create_task(curation_queue.recovery_loop())
        ingest_recovery = asyncio.create_task(document_ingest.retry_background_index())
        course_stop = asyncio.Event()
        course_worker = asyncio.create_task(worker_loop(course_stop))
        try:
            yield
        finally:
            document_ingest.set_background_index_paused(True)
            course_stop.set()
            ingest_recovery.cancel()
            curation_recovery.cancel()
            try:
                for task in (ingest_recovery, curation_recovery):
                    with suppress(asyncio.CancelledError):
                        await task
            finally:
                curation_queue.set_scheduler(None)
                await course_worker


class SPAFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        # StaticFiles 在 Windows 上会把路由路径规范化为反斜杠。
        normalized = path.replace("\\", "/").lstrip("/")
        if normalized == "api" or normalized.startswith("api/"):
            raise HTTPException(404, "未找到指定资源")
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code == 404 and scope["method"] in {"GET", "HEAD"}:
                return FileResponse(Path(self.directory) / "index.html",
                                    headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
            raise
        if response.status_code == 404 and scope["method"] in {"GET", "HEAD"}:
            return FileResponse(Path(self.directory) / "index.html",
                                headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
        if normalized in {"", "index.html"}:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        elif normalized == "sw.js":
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response


def create_app(dist_dir=None) -> FastAPI:
    cloud_auth = get_settings().auth_enabled
    application = FastAPI(
        title="MindNook",
        version="3.9.0",
        lifespan=lifespan,
        docs_url=None if cloud_auth else "/docs",
        redoc_url=None if cloud_auth else "/redoc",
        openapi_url=None if cloud_auth else "/openapi.json",
    )
    trial = load_trial_license()
    application.state.trial_license = trial
    application.add_middleware(UploadBudgetMiddleware)
    if trial.expires_at is not None:
        application.add_middleware(TrialGuardMiddleware, trial=trial)
    application.add_middleware(AuthMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"], allow_headers=["*"],
    )
    for router in (system, documents, runs_router, chat, quizzes, review, cards, search, subjects, ocr, learning_plan, ai,
                   knowledge, mistakes, cram, word_plan, words, writing, chapters, classify, questions, archive,
                   packs, research, profile, today, papers, courses, learning, quotes, variants, good_questions,
                   analogies, retention, notes, teaching_sessions, mastery, categories, curation,
                   data_portability, memories, wisdom, workspace, auth, feedback):
        application.include_router(router, prefix="/api")
    application.include_router(automation_router, prefix="/api")
    application.include_router(checkin)

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        translations = {404: "未找到指定资源", 405: "请求方法不支持"}
        # T41 新接口使用结构化错误体 {detail:{code,message}}；旧接口仍是字符串 detail。
        if isinstance(exc.detail, (dict, list)):
            return JSONResponse(status_code=exc.status_code,
                                content={"detail": exc.detail}, headers=exc.headers)
        detail = str(exc.detail)
        if detail in {"Not Found", "Method Not Allowed"}:
            detail = translations.get(exc.status_code, "请求失败")
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=exc.headers)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = "、".join(".".join(map(str, error["loc"])) for error in exc.errors())
        return JSONResponse(status_code=422, content={"detail": f"请求参数不符合要求：{fields}"})

    @application.exception_handler(ResourceLimitError)
    async def resource_limit(request: Request, exc: ResourceLimitError):
        return JSONResponse(status_code=413, content={"detail": str(exc)})

    @application.exception_handler(StaleDataError)
    async def stale_record(request: Request, exc: StaleDataError):
        return JSONResponse(status_code=409, content={"detail": "记录已被另一请求更新，请刷新后重试"})

    @application.exception_handler(LLMError)
    async def llm_error(request: Request, exc: LLMError):
        return JSONResponse(status_code=503 if isinstance(exc, LLMNotConfigured) else 502,
                            content={"detail": str(exc)})

    @application.exception_handler(CourseGenerationTimeout)
    async def course_timeout(request: Request, exc: CourseGenerationTimeout):
        return JSONResponse(status_code=504, content={"detail": str(exc)})

    @application.exception_handler(SearchNotConfigured)
    async def no_search(request: Request, exc: SearchNotConfigured):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @application.exception_handler(SearchError)
    async def search_error(request: Request, exc: SearchError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.exception("处理请求时发生未预期异常")
        return JSONResponse(status_code=500, content={"detail": "服务器处理失败，请稍后重试"})

    dist = Path(dist_dir) if dist_dir is not None else BUNDLE_DIR / "frontend" / "dist"
    if dist.is_dir():
        application.mount("/", SPAFiles(directory=dist, html=True), name="前端")
    return application


app = create_app()
