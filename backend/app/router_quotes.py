from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import QuotePreference, now
from .schemas import Output
from .services import quotes as service

router = APIRouter(prefix="/quotes", tags=["今日名言"])

Category = Literal["inspiration", "reflection"]
CategoryFilter = Literal["inspiration", "reflection", "all"]


class QuoteOut(Output):
    id: str
    text: str
    author: str
    source: str
    category: Category


class QuoteDetailOut(QuoteOut):
    favorite: bool = False


class TodayQuoteOut(Output):
    date: str
    quote: QuoteOut | None
    favorite: bool = False


class QuotePreferencesOut(Output):
    quote_categories: CategoryFilter = "all"
    quote_enabled: bool = True


class QuotePreferencesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_categories: CategoryFilter | None = None
    quote_enabled: bool | None = None


class FavoriteOut(Output):
    quote_id: str
    favorite: bool


@router.get("/today", response_model=TodayQuoteOut)
def get_today(
    category: CategoryFilter | None = Query(default=None),
    db: Session = Depends(get_db),
):
    user_id = get_settings().default_user_id
    day = service.today_date(now())
    preferences = service.read_preferences(db, user_id)
    if not preferences.quote_enabled:
        return TodayQuoteOut(date=day, quote=None, favorite=False)
    effective = service.resolve_category(category, preferences)
    quote = service.pick_quote(db, user_id, day, effective)
    favorite = bool(quote and service.is_favorite(db, user_id, quote.id))
    return TodayQuoteOut(date=day, quote=quote, favorite=favorite)


@router.get("/favorites", response_model=list[QuoteOut])
def get_favorites(db: Session = Depends(get_db)):
    return service.favorites(db, get_settings().default_user_id)


@router.get("/preferences", response_model=QuotePreferencesOut)
def get_preferences(db: Session = Depends(get_db)):
    return service.read_preferences(db, get_settings().default_user_id)


@router.put("/preferences", response_model=QuotePreferencesOut)
def put_preferences(body: QuotePreferencesIn, db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    record = db.get(QuotePreference, user_id)
    if record is None:
        record = QuotePreference(user_id=user_id)
        db.add(record)
    if body.quote_categories is not None:
        record.quote_categories = body.quote_categories
    if body.quote_enabled is not None:
        record.quote_enabled = body.quote_enabled
    db.commit()
    return service.read_preferences(db, user_id)


@router.get("/{quote_id}", response_model=QuoteDetailOut)
def get_quote(quote_id: str, db: Session = Depends(get_db)):
    quote = service.active_quote(db, quote_id)
    if quote is None:
        raise HTTPException(404, "未找到指定名言")
    return QuoteDetailOut(
        id=quote.id, text=quote.text, author=quote.author, source=quote.source,
        category=quote.category, favorite=service.is_favorite(
            db, get_settings().default_user_id, quote.id),
    )


@router.post("/{quote_id}/favorite", response_model=FavoriteOut)
def favorite_quote(quote_id: str, db: Session = Depends(get_db)):
    quote = service.active_quote(db, quote_id)
    if quote is None:
        raise HTTPException(404, "未找到指定名言")
    service.add_favorite(db, get_settings().default_user_id, quote.id)
    return FavoriteOut(quote_id=quote.id, favorite=True)


@router.delete("/{quote_id}/favorite", response_model=FavoriteOut)
def unfavorite_quote(quote_id: str, db: Session = Depends(get_db)):
    quote = service.active_quote(db, quote_id)
    if quote is None:
        raise HTTPException(404, "未找到指定名言")
    service.remove_favorite(db, get_settings().default_user_id, quote.id)
    return FavoriteOut(quote_id=quote.id, favorite=False)
