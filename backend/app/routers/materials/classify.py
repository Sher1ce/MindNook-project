from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy.orm import Session

from ...db import get_db
from ...services.platform.auth_context import current_user_id
from ...services.materials.classify import classify

router = APIRouter(prefix="/classify", tags=["归类"])


class ClassifyIn(BaseModel):
    text: str = Field(min_length=1)
    hint: Literal["document", "question", "image"] = "document"


@router.post("")
def suggest(body: ClassifyIn, db: Session = Depends(get_db)):
    return classify(db, current_user_id(), body.text, body.hint)
