from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .curation_models import active_chunk
from .db import get_db
from .services.review_queue import due_queue
from .models import Card, Chunk, Document, Quiz, Subject
from .schemas import HealthOut, StatsOut
from .services import embeddings, orchestrator

router = APIRouter(tags=["系统"])


@router.get("/health", response_model=HealthOut)
def health():
    settings = get_settings()
    return HealthOut(
        llm={"configured": bool(settings.deepseek_api_key.strip()), "model": settings.deepseek_model},
        search={"tavily_configured": bool(settings.tavily_api_key.strip())},
        embeddings={
            "mode": "hybrid" if embeddings.is_ready() else "fts5",
            "model": settings.embedding_model,
        },
    )


@router.get("/orchestrator/stats")
@router.get("/system/orchestrator/stats")
def orchestrator_stats():
    """Process-local orchestration counters; never expose question/answer payloads."""
    return orchestrator.get_stats()


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)):
    def count(model, *conditions):
        return db.scalar(select(func.count()).select_from(model).where(
            model.user_id == get_settings().default_user_id, *conditions
        ))
    return StatsOut(subjects=count(Subject), documents=count(Document), chunks=count(Chunk, active_chunk()), quizzes=count(Quiz),
                    review_due=len(due_queue(db)), cards=count(Card))
