"""资域：资料治理任务、待确认建议与自动修改回滚。"""
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.orm import Session

from .config import get_settings
from .curation_models import CurationItem, CurationJob
from .db import get_db
from .services import curation as service

router = APIRouter(prefix="/curation", tags=["资料治理"])


@router.get("/jobs")
def jobs(document_id: str | None = None, status: Literal["queued", "running", "done", "failed"] | None = None,
         limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
         db: Session = Depends(get_db)):
    return service.list_rows(db, CurationJob, get_settings().default_user_id,
                             document_id, status, limit, offset)


@router.get("/items")
def items(document_id: str | None = None, status: Literal["auto_applied", "pending", "accepted", "rejected"] | None = None,
          limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
          db: Session = Depends(get_db)):
    return service.list_rows(db, CurationItem, get_settings().default_user_id,
                             document_id, status, limit, offset)


@router.post("/scan/{document_id}", status_code=202)
def scan(document_id: str, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    job = service.create_job(db, get_settings().default_user_id, document_id, manual=True)
    if job.status == "queued":
        background_tasks.add_task(service.run_job, job.id)
    return service.row_out(job)


@router.post("/items/{item_id}/accept")
def accept(item_id: str, db: Session = Depends(get_db)):
    return service.row_out(service.decide_item(db, get_settings().default_user_id, item_id))


@router.post("/items/{item_id}/reject")
def reject(item_id: str, db: Session = Depends(get_db)):
    return service.row_out(service.decide_item(db, get_settings().default_user_id, item_id, accept=False))


@router.post("/jobs/{job_id}/rollback")
def rollback(job_id: str, db: Session = Depends(get_db)):
    return service.row_out(service.rollback_job(db, get_settings().default_user_id, job_id))
