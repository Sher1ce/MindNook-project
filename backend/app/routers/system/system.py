import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ...config import ROOT_DIR, get_settings, mask_secret, write_env_updates
from ...models.curation_models import active_chunk
from ...db import get_db
from ...services.review.review_queue import due_queue
from ...models import Card, Chunk, Document, Quiz, Subject
from ...schemas import HealthOut, LLMConfigIn, LLMConfigOut, StatsOut, UserLLMConfigIn, UserLLMConfigOut
from ...services.materials import embeddings
from ...services.teaching import orchestrator
from ...services.platform.auth_context import bind_user_llm_context, bound_user_llm_override, current_user_id, is_admin, require_admin
from ...services.platform.auth_service import COOKIE_NAME, session_account
from ...services.platform.license_guard import TrialStatus, check_trial_status
from ...services.platform.user_llm_secrets import (
    UserLLMOverride, build_user_llm_override, delete_user_secret, resolve_effective_llm_config, save_user_secret,
)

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
        allow_shared_llm_fallback=settings.allow_shared_llm_fallback,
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
            "ALLOW_SHARED_LLM_FALLBACK": str(
                body.allow_shared_llm_fallback if "allow_shared_llm_fallback" in body.model_fields_set
                else settings.allow_shared_llm_fallback
            ).lower(),
        })
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _llm_config_out()


def _my_llm_config_out(override: UserLLMOverride | None) -> UserLLMConfigOut:
    settings = get_settings()
    with bind_user_llm_context(override):
        effective = resolve_effective_llm_config(settings)
    personal = override or UserLLMOverride()
    vision_model = personal.vision_model or effective.vision_model
    return UserLLMConfigOut(
        effective_source=effective.source,
        tavily_effective_source=effective.tavily_source,
        allow_shared_llm_fallback=settings.allow_shared_llm_fallback,
        configured=personal.configured,
        api_key_masked=mask_secret(personal.api_key),
        base_url=personal.base_url or effective.base_url,
        model=personal.model or effective.model,
        fast_model=personal.fast_model or effective.fast_model,
        vision_enabled=bool(vision_model),
        vision_model=vision_model,
        tavily_configured=personal.tavily_configured,
        tavily_key_masked=mask_secret(personal.tavily_api_key),
    )


@router.get("/system/my-llm-config", response_model=UserLLMConfigOut)
def get_my_llm_config() -> UserLLMConfigOut:
    return _my_llm_config_out(bound_user_llm_override())


@router.put("/system/my-llm-config", response_model=UserLLMConfigOut)
def update_my_llm_config(body: UserLLMConfigIn, db: Session = Depends(get_db)) -> UserLLMConfigOut:
    user_id = current_user_id()
    fields = body.model_dump(exclude={"vision_enabled"})
    if body.vision_enabled is False:
        fields["vision_model"] = ""
    elif body.vision_enabled and not body.vision_model:
        fields["vision_model"] = body.model or resolve_effective_llm_config().model
    try:
        save_user_secret(db, user_id, **fields)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.commit()
    return _my_llm_config_out(build_user_llm_override(db, user_id))


@router.delete("/system/my-llm-config", response_model=UserLLMConfigOut)
def delete_my_llm_config(db: Session = Depends(get_db)) -> UserLLMConfigOut:
    delete_user_secret(db, current_user_id())
    db.commit()
    return _my_llm_config_out(None)


@router.get("/system/available-models")
def available_models() -> dict:
    effective = resolve_effective_llm_config()
    fallback = [m for m in dict.fromkeys([effective.model.strip(), effective.fast_model.strip()]) if m]
    api_key = effective.api_key.strip()
    base = effective.base_url.strip().rstrip("/")
    if not api_key or not base:
        return {
            "models": fallback,
            "current_model": effective.model.strip(),
            "base_url": base,
            "source": "unconfigured",
        }
    urls = [f"{base}/models"]
    if not base.endswith("/v1"):
        urls.append(f"{base}/v1/models")
    headers = {"Authorization": f"Bearer {api_key}"}
    for url in urls:
        try:
            resp = httpx.get(url, headers=headers, timeout=5.0)
            if resp.status_code == 200:
                payload = resp.json()
                raw_data = payload.get("data") if isinstance(payload, dict) else None
                if isinstance(raw_data, list):
                    ids = [
                        str(item["id"]).strip()
                        for item in raw_data
                        if isinstance(item, dict) and isinstance(item.get("id"), str) and str(item["id"]).strip()
                    ]
                    merged = list(dict.fromkeys([*fallback, *ids]))
                    return {
                        "models": merged,
                        "current_model": effective.model.strip(),
                        "base_url": base,
                        "source": "key_probe",
                    }
        except (httpx.HTTPError, ValueError):
            continue
    return {
        "models": fallback,
        "current_model": effective.model.strip(),
        "base_url": base,
        "source": "fallback",
    }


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
