from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import UserWord, WordReview, now
from .schemas import UserWordOut, WordReviewOut
from .services import wordbook as service, websearch

router = APIRouter(tags=["单词本"])
WordText = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=100)]


class WordIn(BaseModel):
    word: WordText


class ReviewIn(BaseModel):
    result: Literal["known", "fuzzy", "forgot"]


def user_id():
    return get_settings().default_user_id


@router.get("/words/search")
def search(q: str = "", limit: int = Query(20, ge=1, le=500), db: Session = Depends(get_db)):
    owned = set(db.scalars(select(UserWord.word).where(UserWord.user_id == user_id())))
    result = dict(local=[service.entry_out(e["word"], e["word"] in owned) for e in service.search(q, limit)], source="dictionary")
    if not service.wordlist_available():
        result["message"] = "本地词库暂不可用，请检查词库文件"
    return result


@router.post("/words/lookup")
def lookup(body: WordIn, db: Session = Depends(get_db)):
    if service.lookup(body.word):
        return dict(local=service.entry_out(body.word, service.get(db, user_id(), body.word) is not None), web=[])
    return dict(local=None, web=websearch.search_web(f"{body.word} 英文单词 中文释义"))


@router.get("/words/{word}")
def detail(word: str, db: Session = Depends(get_db)):
    if not service.lookup(word):
        raise HTTPException(404, "本地词库没有该词" if service.wordlist_available() else "本地词库暂不可用，请检查词库文件")
    return service.entry_out(word.strip().lower(), service.get(db, user_id(), word) is not None)


@router.get("/wordbook", response_model=list[UserWordOut])
def listing(status: Literal["new", "learning", "mastered"] | None = None,
            due: bool = False, word: WordText | None = None, db: Session = Depends(get_db)):
    statement = select(UserWord).where(UserWord.user_id == user_id())
    if word is not None:
        statement = statement.where(UserWord.word == word)
    if status:
        statement = statement.where(UserWord.status == status)
    if due:
        statement = statement.where(service.due_condition(now()))
    return [service.user_out(i) for i in db.scalars(statement.order_by(UserWord.created_at, UserWord.word))]


@router.post("/wordbook", response_model=UserWordOut)
def add(body: WordIn, db: Session = Depends(get_db)):
    return service.user_out(service.add(db, user_id(), body.word))


@router.get("/wordbook/stats")
def stats(db: Session = Depends(get_db)):
    return service.stats(db, user_id())


@router.get("/wordbook/today")
def today(new: int = Query(10, ge=0, le=500), review: int = Query(20, ge=0, le=500),
          db: Session = Depends(get_db)):
    return service.today(db, user_id(), new, review)


@router.delete("/wordbook/{word}")
def remove(word: WordText, db: Session = Depends(get_db)):
    item = service.get(db, user_id(), word)
    if item is None:
        raise HTTPException(404, "生词本中没有该词")
    db.delete(item)
    db.execute(delete(WordReview).where(WordReview.user_id == user_id(), WordReview.word == word))
    db.commit()
    return {"ok": True}


@router.post("/wordbook/{word}/review", response_model=WordReviewOut)
def review(word: WordText, body: ReviewIn, db: Session = Depends(get_db)):
    return service.review(db, user_id(), word, body.result)
