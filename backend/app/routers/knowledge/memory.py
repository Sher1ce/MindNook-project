"""知域：四层分层会话记忆库中心与自我评述诊断 REST 路由（挂载于 /api/memories）。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...db import get_db
from ...services.knowledge.memory_portrait import Portrait, build_portrait
from ...services.knowledge.memory_merge import MergeIn, merge_memories
from ...schemas import OK
from ...services.platform.auth_context import current_user_id
from ...services.knowledge.memory_bank import (
    ArchiveSessionIn,
    ConsolidateIn,
    ConsolidateOut,
    MemoryCreateIn,
    MemoryListOut,
    MemoryOut,
    MemoryUpdateIn,
    SelfEvalDiagnoseIn,
    SelfEvalDiagnoseOut,
    archive_session_to_memory,
    consolidate_memories,
    create_memory,
    delete_memory,
    diagnose_self_eval,
    list_memories,
    update_memory,
)
from ...services.wisdom.wisdom_memory_md import sync_memory_markdown

router = APIRouter(prefix="/memories", tags=["会话记忆库"])

@router.get("", response_model=MemoryListOut)
def get_memories(
    tier: str | None = None,
    event_kind: str | None = None,
    subject_id: str | None = None,
    chapter_id: str | None = None,
    knowledge_point_id: str | None = None,
    status: str | None = None,
    is_baseline: bool | None = None,
    error_tag: str | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    return list_memories(
        db,
        tier=tier,
        event_kind=event_kind,
        subject_id=subject_id,
        chapter_id=chapter_id,
        knowledge_point_id=knowledge_point_id,
        status=status,
        is_baseline=is_baseline,
        error_tag=error_tag,
        q=q,
        limit=limit,
        offset=offset,
    )

@router.get("/{memory_id}/evidence")
def memory_evidence(memory_id: str, db: Session = Depends(get_db)):
    """Separate editable memory claims from independently recorded point evidence."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from ...models import KnowledgePoint
    from ...models.memory_models import LearnerMemory
    from ...services.knowledge.knowledge_evidence import evidence_for_points, retest_guidance

    uid = current_user_id()
    row = db.scalar(select(LearnerMemory).where(LearnerMemory.user_id == uid, LearnerMemory.id == memory_id))
    if row is None:
        raise HTTPException(404, "未找到指定记忆条目")
    point = db.scalar(select(KnowledgePoint).where(
        KnowledgePoint.user_id == uid, KnowledgePoint.id == row.knowledge_point_id,
    )) if row.knowledge_point_id else None
    records = evidence_for_points(db, [point]) if point else []
    summary = retest_guidance(point, records) if point else None
    return {"memory": MemoryOut.model_validate(row), "memory_kind": row.memory_kind,
            "point_evidence": summary,
            "recent_evidence": [{"id": r.id, "source": r.source, "correct": r.correct,
                                 "independent": r.independent, "created_at": r.created_at}
                                for r in records[:10]]}


@router.post("", response_model=MemoryOut)
def post_memory(body: MemoryCreateIn, db: Session = Depends(get_db)):
    row = create_memory(db, body)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return MemoryOut.model_validate(row)

@router.patch("/{memory_id}", response_model=MemoryOut)
def patch_memory(memory_id: str, body: MemoryUpdateIn, db: Session = Depends(get_db)):
    row = update_memory(db, memory_id, body)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return MemoryOut.model_validate(row)

@router.delete("/{memory_id}", response_model=OK)
def remove_memory(memory_id: str, db: Session = Depends(get_db)):
    delete_memory(db, memory_id)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return OK()

@router.post("/consolidate", response_model=ConsolidateOut)
def post_consolidate(
    body: ConsolidateIn | None = None, db: Session = Depends(get_db)
):
    payload = body or ConsolidateIn()
    result = consolidate_memories(
        db, subject_id=payload.subject_id, practice_batch=payload.practice_batch
    )
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return result

@router.post("/archive-session", response_model=MemoryOut)
def post_archive_session(body: ArchiveSessionIn, db: Session = Depends(get_db)):
    result = archive_session_to_memory(db, body)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return result

@router.post("/self-eval-diagnose", response_model=SelfEvalDiagnoseOut)
def post_self_eval_diagnose(body: SelfEvalDiagnoseIn, db: Session = Depends(get_db)):
    result = diagnose_self_eval(db, body)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return result


@router.post("/merge", response_model=MemoryOut)
def merge(body: MergeIn, db: Session = Depends(get_db)):
    row = merge_memories(db, current_user_id(), body)
    db.commit()
    sync_memory_markdown(db, current_user_id())
    return MemoryOut.model_validate(row)


@router.get("/portrait", response_model=Portrait)
def portrait(db: Session = Depends(get_db)):
    return build_portrait(db, current_user_id())


@router.post("/portrait/refresh", response_model=Portrait)
def refresh_portrait(db: Session = Depends(get_db)):
    return build_portrait(db, current_user_id(), enrich=True)
