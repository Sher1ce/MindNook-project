from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import ArchiveJob, Subject
from ...schemas import ArchiveIn, ArchiveJobOut, ArchiveJobPage, OK
from ...services.materials import archive as service
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned

router = APIRouter(tags=["学科归档"])


@router.post("/subjects/{subject_id}/archive", status_code=202, response_model=ArchiveJobOut)
def create_archive(subject_id: str, background_tasks: BackgroundTasks, response: Response,
                   body: ArchiveIn | None = None, db: Session = Depends(get_db)):
    job = service.create_job(db, current_user_id(), subject_id,
                             body.max_batches if body else 40,
                             incremental=body.incremental if body else True)
    if job.mode == "noop":
        response.status_code = 200
    else:
        background_tasks.add_task(service.run_job, job.id)
    return service.job_out(db, job)


@router.get("/archive/jobs", response_model=ArchiveJobPage)
def archive_jobs(subject_id: str | None = None, limit: int = Query(20, ge=1, le=100),
                 offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    user_id = current_user_id()
    if subject_id is not None:
        owned(db, Subject, subject_id)
    query = select(ArchiveJob).where(ArchiveJob.user_id == user_id)
    if subject_id is not None:
        query = query.where(ArchiveJob.subject_id == subject_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    jobs = db.scalars(query.order_by(ArchiveJob.created_at.desc(), ArchiveJob.id.desc())
                      .limit(limit).offset(offset)).all()
    return ArchiveJobPage(items=[service.job_out(db, job) for job in jobs], total=total)


@router.get("/archive/jobs/{job_id}", response_model=ArchiveJobOut)
def get_archive(job_id: str, db: Session = Depends(get_db)):
    return service.job_out(db, owned(db, ArchiveJob, job_id))


@router.get("/archive/jobs/{job_id}/markdown")
def download_archive(job_id: str, db: Session = Depends(get_db)):
    job = owned(db, ArchiveJob, job_id)
    markdown = service.markdown_of(db, job)
    subject = owned(db, Subject, job.subject_id)
    filename = quote(f"{subject.name}-学科归档.md", safe="")
    return PlainTextResponse(markdown, media_type="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
    })


@router.get("/subjects/{subject_id}/archives", response_model=list[ArchiveJobOut])
def list_archives(subject_id: str, db: Session = Depends(get_db)):
    subject = owned(db, Subject, subject_id)
    jobs = db.scalars(select(ArchiveJob).where(
        ArchiveJob.subject_id == subject.id, ArchiveJob.user_id == subject.user_id,
    ).order_by(ArchiveJob.created_at.desc(), ArchiveJob.id.desc()).limit(20)).all()
    return [service.job_out(db, job) for job in jobs]


@router.delete("/archive/jobs/{job_id}", response_model=OK)
def delete_archive(job_id: str, db: Session = Depends(get_db)):
    service.delete_job(db, owned(db, ArchiveJob, job_id))
    return OK()
