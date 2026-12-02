from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import WritingSubmission, WritingTask
from ...schemas import (
    WritingGenerateIn, WritingLevel, WritingStats, WritingSubmissionIn, WritingSubmissionOut,
    WritingSubmissionSummary, WritingTaskIn, WritingTaskOut, WritingType,
)
from ...services.teaching import writing as service
from ...services.platform import idempotency
from ...services.platform.auth_context import current_user_id

router = APIRouter(prefix="/writing", tags=["写作助手"])


def user_id():
    return current_user_id()


@router.post("/tasks/generate", response_model=WritingTaskOut)
def generate(body: WritingGenerateIn, db: Session = Depends(get_db),
             idempotency_key: str | None = Header(None)):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    payload = body.model_dump(exclude={"idempotency_key"})
    return idempotency.execute(db, "writing.generate", key, payload,
                              lambda: WritingTaskOut.model_validate(
                                  service.generate_task(db, user_id(), **payload, commit=False)))


@router.post("/tasks", response_model=WritingTaskOut)
def create(body: WritingTaskIn, db: Session = Depends(get_db)):
    if not body.prompt.strip():
        raise HTTPException(422, "题面不能为空")
    task = WritingTask(user_id=user_id(), source="user", **body.model_dump())
    db.add(task)
    db.commit()
    return task


@router.get("/tasks", response_model=list[WritingTaskOut])
def tasks(type: WritingType | None = None, level: WritingLevel | None = None,
          limit: int = Query(20, ge=1, le=500), db: Session = Depends(get_db)):
    statement = select(WritingTask).where(WritingTask.user_id == user_id())
    if type:
        statement = statement.where(WritingTask.type == type)
    if level:
        statement = statement.where(WritingTask.level == level)
    return db.scalars(statement.order_by(WritingTask.created_at.desc(), WritingTask.id.desc()).limit(limit)).all()


@router.get("/tasks/{id}", response_model=WritingTaskOut)
def task_detail(id: str, db: Session = Depends(get_db)):
    return service.owned(db, WritingTask, id, user_id())


@router.post("/submissions", response_model=WritingSubmissionOut)
def submit(body: WritingSubmissionIn, db: Session = Depends(get_db),
           idempotency_key: str | None = Header(None)):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    payload = body.model_dump(exclude={"idempotency_key"})
    return idempotency.execute(db, "writing.submit", key, payload, lambda: WritingSubmissionOut.model_validate(
        service.submission_out(db, service.grade_submission(db, user_id(), payload, commit=False)),
    ))


@router.get("/submissions", response_model=list[WritingSubmissionSummary])
def submissions(limit: int = Query(20, ge=1, le=500), task_id: str | None = None,
                db: Session = Depends(get_db)):
    statement = select(WritingSubmission, WritingTask.prompt).outerjoin(WritingTask, and_(
        WritingTask.id == WritingSubmission.task_id, WritingTask.user_id == user_id(),
    )).where(WritingSubmission.user_id == user_id())
    if task_id is not None:
        statement = statement.where(WritingSubmission.task_id == task_id)
    items = db.execute(statement.order_by(
        WritingSubmission.created_at.desc(), WritingSubmission.id.desc(),
    ).limit(limit)).all()
    return [service.submission_summary(item, prompt) for item, prompt in items]


@router.get("/submissions/{id}", response_model=WritingSubmissionOut)
def submission_detail(id: str, db: Session = Depends(get_db)):
    return service.submission_out(db, service.owned(db, WritingSubmission, id, user_id()))


@router.get("/stats", response_model=WritingStats)
def stats(db: Session = Depends(get_db)):
    return service.stats(db, user_id())
