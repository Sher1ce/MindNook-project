from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Card
from ...schemas import CardOut, CardsIn, OK
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned, validate_documents
from ...services.teaching.quiz import generate_cards
from ...services.materials.retrieval import retrieve

router = APIRouter(prefix="/cards", tags=["卡片"])


@router.post("/generate", response_model=list[CardOut])
def create_cards(body: CardsIn, db: Session = Depends(get_db)):
    validate_documents(db, body.document_ids)
    hits = retrieve(db, "", body.document_ids)
    if not hits:
        raise HTTPException(422, "没有可用资料，请先导入文档")
    generated = generate_cards(body.model_dump(), hits)
    cards = [Card(**item.model_dump()) for item in generated]
    db.add_all(cards)
    db.commit()
    return cards


@router.get("", response_model=list[CardOut])
def list_cards(document_id: str | None = None, db: Session = Depends(get_db)):
    query = select(Card).where(Card.user_id == current_user_id())
    if document_id:
        query = query.where(Card.source_document_id == document_id)
    return db.scalars(query.order_by(Card.created_at.desc())).all()


@router.delete("/{card_id}", response_model=OK)
def delete_card(card_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, Card, card_id))
    db.commit()
    return OK()
