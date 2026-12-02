from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, field_serializer
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Analogy
from ...schemas import OK
from ...services.teaching import analogies as service
from ...services.materials.documents import owned

router = APIRouter(prefix="/analogies", tags=["类比教学资产库"])


class AnalogyIn(service.ExtractedAnalogy):
    subject_id: str
    knowledge_point_id: str | None = None
    source: Literal["manual", "extracted", "golden"] = "manual"


class AnalogyOut(AnalogyIn):
    model_config = ConfigDict(from_attributes=True)
    id: str
    user_id: str
    created_at: datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value):
        return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


class ExtractIn(BaseModel):
    subject_id: str


@router.get("", response_model=list[AnalogyOut])
def list_analogies(subject_id: str | None = None, q: str = "", db: Session = Depends(get_db)):
    return service.list_analogies(db, subject_id, q)


@router.post("", response_model=AnalogyOut)
def create_analogy(body: AnalogyIn, db: Session = Depends(get_db)):
    return service.create_analogy(db, body)


@router.post("/extract", response_model=list[AnalogyOut])
def extract_analogies(body: ExtractIn, db: Session = Depends(get_db)):
    return service.extract_analogies(db, body.subject_id)


@router.get("/relevant", response_model=list[AnalogyOut])
def relevant_analogies(knowledge_point_id: str, db: Session = Depends(get_db)):
    return service.relevant_analogies(db, knowledge_point_id)


@router.delete("/{analogy_id}", response_model=OK)
def delete_analogy(analogy_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, Analogy, analogy_id))
    db.commit()
    return OK()
