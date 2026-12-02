from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...db import get_db
from ...schemas import DocumentOut
from ...services.materials import packs as service
from ...services.platform.auth_context import current_user_id

router = APIRouter(prefix="/packs", tags=["公共知识包"])


class PackInstallIn(BaseModel):
    subject_id: str | None = None


class PackInstallOut(BaseModel):
    created: int
    skipped: int
    documents: list[DocumentOut]


@router.get("")
def list_packs(db: Session = Depends(get_db)):
    return service.list_packs(db, current_user_id())


@router.get("/{pack_id}")
def pack_detail(pack_id: str):
    pack = service.get_pack(pack_id)
    return {**{key: value for key, value in pack.items() if key != "documents"},
            "doc_count": len(pack["documents"]),
            "documents": [{"title": item["title"], "char_count": len(item["content"])}
                          for item in pack["documents"]]}


@router.get("/{pack_id}/preview")
def preview(pack_id: str):
    pack = service.get_pack(pack_id)
    document = pack["documents"][0]
    return {"id": pack_id, "title": document["title"], "preview": document["content"][:800]}


@router.post("/{pack_id}/install", response_model=PackInstallOut)
def install(pack_id: str, body: PackInstallIn | None = None, db: Session = Depends(get_db)):
    return service.install_pack(db, current_user_id(), pack_id,
                                body.subject_id if body else None)
