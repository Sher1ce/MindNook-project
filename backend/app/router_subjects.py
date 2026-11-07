from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import ArchiveJob, Chunk, Document, Subject
from .schemas import OK, SubjectIn, SubjectOut, SubjectPatch
from .services.documents import owned

router = APIRouter(prefix="/subjects", tags=["学科"])


def subject_out(db: Session, subject: Subject) -> SubjectOut:
    return subjects_out(db, [subject])[0]


def subjects_out(db, subjects):
    if not subjects:
        return []
    identifiers = [subject.id for subject in subjects]
    user_id = subjects[0].user_id
    documents = dict(db.execute(select(Document.subject_id, func.count()).where(
        Document.subject_id.in_(identifiers), Document.user_id == user_id,
    ).group_by(Document.subject_id)).all())
    chunks = dict(db.execute(select(Document.subject_id, func.count()).join(
        Chunk, Chunk.document_id == Document.id,
    ).where(Document.subject_id.in_(identifiers), Document.user_id == user_id,
            Chunk.user_id == user_id).group_by(Document.subject_id)).all())
    archives = dict(db.execute(select(ArchiveJob.subject_id, func.count()).where(
        ArchiveJob.subject_id.in_(identifiers), ArchiveJob.user_id == user_id,
    ).group_by(ArchiveJob.subject_id)).all())
    return [SubjectOut(
        **{key: getattr(subject, key) for key in SubjectOut.model_fields
           if key not in {"document_count", "chunk_count", "archive_count"}},
        document_count=documents.get(subject.id, 0), chunk_count=chunks.get(subject.id, 0),
        archive_count=archives.get(subject.id, 0),
    ) for subject in subjects]


def save_subject(db: Session, subject: Subject, values: dict) -> SubjectOut:
    if "name" in values:
        name = (values["name"] or "").strip()
        if not name:
            raise HTTPException(400, "学科名不能为空")
        duplicate = db.scalar(select(Subject.id).where(
            Subject.user_id == get_settings().default_user_id,
            Subject.name == name, Subject.id != subject.id,
        ))
        if duplicate is not None:
            raise HTTPException(400, "学科名已存在")
        values["name"] = name
    for key, value in values.items():
        if value is None and key in {"color", "icon"}:
            raise HTTPException(400, "颜色和图标不能为空")
        setattr(subject, key, value)
    db.add(subject)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(400, "学科名已存在") from exc
    return subject_out(db, subject)


@router.get("", response_model=list[SubjectOut])
def list_subjects(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.scalars(select(Subject).where(
        Subject.user_id == get_settings().default_user_id
    ).order_by(Subject.created_at.asc(), Subject.id).limit(limit)).all()
    return subjects_out(db, rows)


@router.post("", response_model=SubjectOut)
def create_subject(body: SubjectIn, db: Session = Depends(get_db)):
    subject = Subject(user_id=get_settings().default_user_id)
    return save_subject(db, subject, body.model_dump())


@router.patch("/{subject_id}", response_model=SubjectOut)
def patch_subject(subject_id: str, body: SubjectPatch, db: Session = Depends(get_db)):
    return save_subject(db, owned(db, Subject, subject_id), body.model_dump(exclude_unset=True))


@router.delete("/{subject_id}", response_model=OK)
def delete_subject(subject_id: str, db: Session = Depends(get_db)):
    subject = owned(db, Subject, subject_id)
    # 旧库新增的列没有外键约束，因此显式解除关联。
    db.execute(update(Document).where(Document.subject_id == subject.id).values(subject_id=None))
    db.delete(subject)
    db.commit()
    return OK()
