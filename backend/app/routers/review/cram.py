from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...db import get_db
from ...config import get_settings
from ...schemas import CramOut
from ...services.review.cram import today
from ...services.platform import entry_compat

router = APIRouter(prefix="/cram", tags=["考试救急"])


@router.get("/today", response_model=CramOut, deprecated=True,
            description=entry_compat.DESCRIPTION + " limit 仅限制兼容返回长度。",
            dependencies=[Depends(entry_compat.compatibility_headers)])
def cram_today(limit: int = Query(10, ge=1, le=500), db: Session = Depends(get_db)):
    if get_settings().r7_compat_projection:
        return entry_compat.cram_today(db, limit)
    return today(db, limit)
