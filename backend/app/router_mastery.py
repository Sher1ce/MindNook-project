from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .services.mastery_map import mastery_map

router = APIRouter(prefix="/mastery", tags=["知识点掌握热力图"])


@router.get("/map")
def get_mastery_map(subject_id: str | None = None, db: Session = Depends(get_db)):
    return mastery_map(db, get_settings().default_user_id, subject_id or None)
