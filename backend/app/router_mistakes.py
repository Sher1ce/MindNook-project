from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .db import get_db
from .schemas import MistakeIn, MistakeOut
from .services.mistakes import create_mistake

router = APIRouter(prefix="/mistakes", tags=["错题"])


@router.post("", response_model=MistakeOut)
def add_mistake(body: MistakeIn, db: Session = Depends(get_db)):
    return create_mistake(db, body.model_dump())
