from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ...config import ROOT_DIR, get_settings, mask_secret, write_env_updates
from ...models.curation_models import active_chunk
from ...db import get_db
from ...services.review.review_queue import due_queue
from ...models import Card, Chunk, Document, Quiz, Subject
from ...schemas import HealthOut, LLMConfigIn, LLMConfigOut, StatsOut
from ...services.materials import embeddings
from ...services.teaching import orchestrator
from ...services.platform.auth_context import current_user_id, is_admin, require_admin
from ...services.platform.auth_service import COOKIE_NAME, session_account
from ...services.platform.license_guard import TrialStatus, check_trial_status

router = APIRouter(tags=["系统"])


@router.get("/system/trial-status", response_model=TrialStatus)
def trial_status(request: Request) -> TrialStatus:
    return check_trial_status(request.app.state.trial_license)


def _llm_config_out() -> LLMConfigOut:
    settings = get_settings()
    key = settings.deepseek_api_key.strip()
    tavily = settings.tavily_api_key.strip()
    vision_model = settings.vision_model.strip()
    can_edit = is_admin()
    return LLMConfigOut(
        can_edit=can_edit,
        configured=bool(key),
        api_key_masked=mask_secret(key) if can_edit else "",
        base_url=settings.deepseek_base_url,
        model=settings.deepseek_model,
        fast_model=settings.deepseek_fast_model.strip(),
        vision_enabled=bool(vision_model),
        vision_model=vision_model,
        tavily_configured=bool(tavily),
        tavily_key_masked=mask_secret(tavily) if can_edit else "",
        data_dir=ROOT_DIR.as_posix() if can_edit else "",
    )


@router.get("/system/llm-config", response_model=LLMConfigOut)
def get_llm_config():
    return _llm_config_out()


@router.put("/system/llm-config", response_model=LLMConfigOut)
def update_llm_config(body: LLMConfigIn):
    require_admin()
    settings = get_settings()
    if body.clear_api_key:
        api_key = ""
    elif body.api_key:
        api_key = body.api_key
    elif body.base_url == settings.deepseek_base_url:
        api_key = settings.deepseek_api_key.strip()
    else:
        api_key = ""

    if body.clear_tavily_key:
        tavily_key = ""
    elif body.tavily_api_key:
        tavily_key = body.tavily_api_key
    else:
        tavily_key = settings.tavily_api_key.strip()

    try:
        write_env_updates({
            "DEEPSEEK_API_KEY": api_key,
            "DEEPSEEK_BASE_URL": body.base_url,
            "DEEPSEEK_MODEL": body.model,
            "DEEPSEEK_FAST_MODEL": body.fast_model,
            "VISION_MODEL": body.model if body.vision_enabled else "",
            "TAVILY_API_KEY": tavily_key,
        })
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _llm_config_out()


@router.get("/health", response_model=HealthOut)
def health(request: Request, db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(503, "数据库暂不可用") from exc
    settings = get_settings()
    hide_details = settings.auth_enabled and session_account(db, request.cookies.get(COOKIE_NAME)) is None
    return HealthOut(
        db="ok",
        llm={
            "configured": bool(settings.deepseek_api_key.strip()),
            "model": "" if hide_details else settings.deepseek_model,
        },
        search={"tavily_configured": bool(settings.tavily_api_key.strip())},
        embeddings={
            "mode": "hybrid" if embeddings.is_ready() else "fts5",
            "model": "" if hide_details else settings.embedding_model,
        },
    )


@router.get("/system/orchestrator/stats")
def orchestrator_stats():
    """Process-local orchestration counters; never expose question/answer payloads."""
    require_admin()
    return orchestrator.get_stats()


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)):
    def count(model, *conditions):
        return db.scalar(select(func.count()).select_from(model).where(
            model.user_id == current_user_id(), *conditions
        ))
    return StatsOut(subjects=count(Subject), documents=count(Document), chunks=count(Chunk, active_chunk()), quizzes=count(Quiz),
                    review_due=len(due_queue(db)), cards=count(Card))
