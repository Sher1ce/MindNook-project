from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import UserWord, WordReview, now
from ...schemas import UserWordOut, WordDetailOut, WordReviewOut
from ...schemas.review import PlanContext
from ...services.review import wordbook as service
from ...services.agent import websearch
from ...services.platform import idempotency
from ...services.platform.auth_context import current_user_id
from ...services.teaching.plan_execution import validate_plan_context

router = APIRouter(tags=["单词本"])
WordText = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=100)]


class WordIn(BaseModel):
    word: WordText


class ReviewIn(BaseModel):
    result: Literal["known", "fuzzy", "forgot"]
    plan_context: PlanContext | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class ExamplesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    regenerate: bool = False


def user_id():
    return current_user_id()


@router.get("/words/search")
def search(q: str = "", limit: int = Query(20, ge=1, le=500), db: Session = Depends(get_db)):
    owned = set(db.scalars(select(UserWord.word).where(UserWord.user_id == user_id())))
    entries = service.search(q, limit)
    examples = service.resolve_examples_batch(db, user_id(), [e["word"] for e in entries])
    result = dict(local=[service.entry_out(e["word"], e["word"] in owned, examples.get(e["word"]))
                         for e in entries], source="dictionary")
    if not service.wordlist_available():
        result["message"] = "本地词库暂不可用，请检查词库文件"
    return result


@router.post("/words/lookup")
def lookup(body: WordIn, db: Session = Depends(get_db)):
    if service.lookup(body.word):
        return dict(local=service.detail_out(db, user_id(), body.word), web=[])
    return dict(local=None, web=websearch.search_web(f"{body.word} 英文单词 中文释义"))


@router.get("/words/{word}", response_model=WordDetailOut)
def detail(word: str, db: Session = Depends(get_db)):
    return service.detail_out(db, user_id(), word)


@router.post("/words/{word}/examples")
def examples(word: str, body: ExamplesIn, db: Session = Depends(get_db)):
    normalized = service.normalize_word(word)
    items, cached, message = service.generate_examples(db, user_id(), normalized, body.regenerate)
    result = dict(word=normalized, examples=items, cached=cached)
    if message:
        result["message"] = message
    return result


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
def review(word: WordText, body: ReviewIn, db: Session = Depends(get_db),
           idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    if key is None and body.plan_context is not None:
        key = "plan:" + body.plan_context.task_id

    def action():
        item = service.get(db, user_id(), word)
        validate_plan_context(db, user_id=user_id(), plan_context=body.plan_context,
                              action_kind="word", ref_id=item.id if item else word)
        return service.review(db, user_id(), word, body.result, commit=False)

    return idempotency.execute(db, "word_review:" + word, key, body.model_dump(), action)
