from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import KnowledgePoint
from .schemas import KnowledgePointDetail, KnowledgePointIn, KnowledgePointOut, KnowledgePointPatch, OK
from .services.documents import owned, validate_subject
from .services.knowledge import merge_points, normalized_name, point_detail, point_out, upsert_points

router = APIRouter(prefix="/knowledge-points", tags=["知识点"])


@router.get("", response_model=list[KnowledgePointOut])
def list_points(subject_id: str | None = None, q: str = "", chapter_id: str | None = None,
                sort: Literal["mastery", "importance", "recent"] = "mastery",
                db: Session = Depends(get_db)):
    query = select(KnowledgePoint).where(KnowledgePoint.user_id == get_settings().default_user_id)
    if subject_id is not None:
        query = query.where(KnowledgePoint.subject_id == (None if subject_id == "none" else subject_id))
    rows = db.scalars(query.order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    rows = [kp for kp in rows if not q or q.casefold() in (kp.name + kp.summary + kp.detail).casefold()]
    if sort == "recent":
        rows.sort(key=lambda kp: kp.last_activity_at, reverse=True)
    results = [point_out(db, kp) for kp in rows]
    if chapter_id is not None:
        results = [kp for kp in results if (not kp.chapter_ids if chapter_id == "none"
                                           else chapter_id in kp.chapter_ids)]
    if sort != "recent":
        results.sort(key=lambda kp: getattr(kp, sort), reverse=sort == "importance")
    return results


@router.get("/{point_id}", response_model=KnowledgePointDetail)
def get_point(point_id: str, db: Session = Depends(get_db)):
    return point_detail(db, owned(db, KnowledgePoint, point_id))


@router.post("", response_model=KnowledgePointOut)
def create_point(body: KnowledgePointIn, db: Session = Depends(get_db)):
    validate_subject(db, body.subject_id)
    points = upsert_points(db, get_settings().default_user_id, body.subject_id, None, [body.model_dump()])
    db.commit()
    return point_out(db, points[0])


@router.patch("/{point_id}", response_model=KnowledgePointOut)
def patch_point(point_id: str, body: KnowledgePointPatch, db: Session = Depends(get_db)):
    kp = owned(db, KnowledgePoint, point_id)
    values = body.model_dump(exclude_unset=True)
    if any(value is None for key, value in values.items() if key != "subject_id"):
        raise HTTPException(422, "知识点字段不能为空")
    if "subject_id" in values:
        validate_subject(db, values["subject_id"])
    name = values.get("name", kp.name).strip()
    if not normalized_name(name):
        raise HTTPException(422, "知识点名称不能为空或只有标点")
    subject_id = values.get("subject_id", kp.subject_id)
    candidates = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == kp.user_id, KnowledgePoint.subject_id == subject_id,
        KnowledgePoint.id != kp.id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    duplicate = next((item for item in candidates if normalized_name(item.name) == normalized_name(name)), None)
    for field, value in values.items():
        if duplicate is not None:
            if field in {"summary", "detail"} and len(value) <= len(getattr(kp, field)):
                continue
            if field == "importance":
                value = max(kp.importance, value)
        setattr(kp, field, value.strip() if field == "name" else value)
    if duplicate is not None:
        kp = merge_points(db, kp, duplicate)
    db.commit()
    return point_out(db, kp)


@router.delete("/{point_id}", response_model=OK)
def delete_point(point_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, KnowledgePoint, point_id))
    db.commit()
    return OK()
