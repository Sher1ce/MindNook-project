from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .services import mastery_overview as service
from .services.mastery_map import mastery_map

router = APIRouter(prefix="/mastery", tags=["知识点掌握热力图"])


@router.get("/map")
def get_mastery_map(subject_id: str | None = None, db: Session = Depends(get_db)):
    return mastery_map(db, get_settings().default_user_id, subject_id or None)


@router.get("/overview")
def get_mastery_overview(db: Session = Depends(get_db)):
    """按学科六档计数/比例 + 已掌握数 + 近 14 天有证据的知识点数（无 NaN）。"""
    return service.mastery_overview(db, get_settings().default_user_id)


@router.get("/weak")
def get_weak_points(per_subject: int = Query(3, ge=1, le=10),
                    include_error_tags: bool = False,
                    db: Session = Depends(get_db)):
    """按学科分组的真薄弱（每科 ≤per_subject 条）+ 全局待学数。"""
    return service.weak_by_subject(db, get_settings().default_user_id,
                                   per_subject=per_subject,
                                   include_error_tags=include_error_tags)
