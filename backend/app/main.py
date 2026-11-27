from contextlib import asynccontextmanager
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
from .router_cards import router as cards
from .router_ai import router as ai
from .router_analogies import router as analogies
from .router_auth import router as auth
from .router_chat import router as chat
from .router_checkin import router as checkin
from .router_data import router as data_portability
from .router_documents import router as documents
from .router_ocr import router as ocr
from .router_quizzes import router as quizzes
from .router_quizzes import variants_router as variants
from .router_quotes import router as quotes
from .router_review import router as review
from .router_search import router as search
from .router_system import router as system
from .router_subjects import router as subjects
from .router_categories import router as categories
from .router_curation import router as curation
from .router_knowledge import router as knowledge
from .router_mastery import router as mastery
from .router_mistakes import router as mistakes
from .router_good_questions import router as good_questions
from .router_cram import router as cram
from .router_words import router as words
from .router_word_plan import router as word_plan
from .router_writing import router as writing
from .router_chapters import router as chapters
from .router_classify import router as classify
from .router_questions import router as questions
from .router_archive import router as archive
from .router_packs import router as packs
from .router_research import router as research
from .router_profile import router as profile
from .router_today import router as today
from .router_papers import router as papers
from .router_courses import router as courses
from .router_learning import router as learning
from .router_learning_plan import router as learning_plan
from .router_teaching_session import router as teaching_sessions
from .router_retention import router as retention
from .router_notes import router as notes
from .router_memory import router as memories
from .router_wisdom import router as wisdom
from .router_workspace import router as workspace
from .services.websearch import SearchError, SearchNotConfigured
from .services.limits import ResourceLimitError
from .services.auth_service import AuthMiddleware
from .services.license_guard import TrialLicense, load_trial_license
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
    from .services import archive as archive_service
    from .services import curation as curation_service, curation_queue
    from .services import documents as document_service
    document_service.recover_processing_documents()
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="persistent-jobs") as recovery:
        curation_queue.set_scheduler(recovery.submit)
        for job_id in archive_service.recover_jobs():
            recovery.submit(archive_service.run_job, job_id)
        for job_id in curation_service.recover_jobs():
            curation_queue.submit_job(job_id)
        curation_recovery = asyncio.create_task(curation_queue.recovery_loop())
        try:
            yield
        finally:
            curation_recovery.cancel()
            try:
                await curation_recovery
            except asyncio.CancelledError:
                pass
            curation_queue.set_scheduler(None)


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
                return FileResponse(Path(self.directory) / "index.html")
            raise
        if response.status_code == 404 and scope["method"] in {"GET", "HEAD"}:
            return FileResponse(Path(self.directory) / "index.html")
        return response


def create_app(dist_dir=None) -> FastAPI:
    cloud_auth = get_settings().auth_enabled
    application = FastAPI(
        title="MindNook",
        version="3.0.0",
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
    for router in (system, documents, chat, quizzes, review, cards, search, subjects, ocr, learning_plan, ai,
                   knowledge, mistakes, cram, word_plan, words, writing, chapters, classify, questions, archive,
                   packs, research, profile, today, papers, courses, learning, quotes, variants, good_questions,
                   analogies, retention, notes, teaching_sessions, mastery, categories, curation,
                   data_portability, memories, wisdom, workspace, auth):
        application.include_router(router, prefix="/api")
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
