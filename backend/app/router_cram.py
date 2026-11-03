from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .db import get_db
from .schemas import CramOut
from .services.cram import today

router = APIRouter(prefix="/cram", tags=["考试救急"])


@router.get("/today", response_model=CramOut)
def cram_today(limit: int = Query(10, ge=1, le=500), db: Session = Depends(get_db)):
    return today(db, limit)
