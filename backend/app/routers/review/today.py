from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...models import KnowledgePoint, ReviewItem, TodayKnowledgeCompletion, UserWord, WordReview, now
from ...schemas import OK, Output, Timestamp
from ...schemas.quick_review import QuickReviewItem, QuickReviewQuestion, QuickReviewStart
from ...services.review import quick_review
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned
from ...services.knowledge.knowledge import point_groups
from ...services.knowledge.mastery_policy import weak_points
from ...services.review.wordbook import due_condition
from ...services.review.review_queue import due_queue
from ...services.platform import entry_compat

router = APIRouter(prefix="/today", tags=["今日任务"])

@router.get("/quick-review", response_model=list[QuickReviewItem])
def quick_review_items(db: Session = Depends(get_db)):
    return quick_review.candidates(db)


@router.post("/quick-review/start", response_model=QuickReviewQuestion)
def start_quick_review(body: QuickReviewStart, db: Session = Depends(get_db)):
    return quick_review.start(db, body.target_id)


class TodayTask(Output):
    id: str
    title: str
    entry_url: str


class TodayCategory(Output):
    count: int
    estimated_minutes: int
    entry_url: str
    items: list[TodayTask] = Field(default_factory=list)


class TodayOut(Output):
    date: str
    generated_at: Timestamp
    total: int
    estimated_minutes: int
    reviews: TodayCategory
    words: TodayCategory
    knowledge_points: TodayCategory
    completed: bool


def today_date(timestamp):
    # 学习日按北京时间划分，到期判断仍沿用数据库 UTC 时间。
    return (timestamp + timedelta(hours=8)).date().isoformat()


def category(items, minutes, entry_url):
    return TodayCategory(count=len(items), estimated_minutes=len(items) * minutes,
                         entry_url=entry_url, items=items)


@router.get("", response_model=TodayOut, deprecated=True,
            description=entry_compat.DESCRIPTION + " total 仅指 review/word/弱点 practice 三类。",
            dependencies=[Depends(entry_compat.compatibility_headers)])
def get_today(db: Session = Depends(get_db)):
    if get_settings().r7_compat_projection:
        return entry_compat.today(db)
    user_id = current_user_id()
    timestamp = now()
    day = today_date(timestamp)
    day_start = datetime.fromisoformat(day) - timedelta(hours=8)
    reviews = [TodayTask(id=item.id, title=question.stem,
                         entry_url=f"/review?item={quote(item.id, safe='')}")
               for item, question, *_ in due_queue(db, timestamp=timestamp)]
    words = [TodayTask(id=item.word, title=item.word,
                      entry_url=f"/english?tab=words&word={quote(item.word, safe='')}")
             for item in db.scalars(select(UserWord).where(
                 UserWord.user_id == user_id, due_condition(timestamp),
             ).order_by(UserWord.due_at, UserWord.word))]
    points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == user_id)).all()
    completed_ids = set(db.scalars(select(TodayKnowledgeCompletion.knowledge_point_id).where(
        TodayKnowledgeCompletion.user_id == user_id, TodayKnowledgeCompletion.date == day,
    )))
    groups = [group for group in point_groups(points)
              if not any(point.id in completed_ids for point in group)]
    # Grouping is presentation only: choose an actually weak member, never a
    # recomputed group status or legacy numeric mastery.
    candidates = weak_points(db)
    group_by_id = {point.id: index for index, group in enumerate(groups) for point in group}
    selected_groups = set()
    weak = []
    for point in candidates:
        group_index = group_by_id.get(point.id)
        if group_index is not None and group_index not in selected_groups:
            weak.append(point)
            selected_groups.add(group_index)
    knowledge = [TodayTask(id=point.id, title=point.name,
                           entry_url=f"/knowledge?kp={quote(point.id, safe='')}") for point in weak]
    categories = dict(reviews=category(reviews, 3, "/review"),
                      words=category(words, 1, "/english?tab=words"),
                      knowledge_points=category(knowledge, 5, "/knowledge"))
    total = sum(item.count for item in categories.values())
    reviewed_today = db.scalar(select(ReviewItem.id).where(
        ReviewItem.user_id == user_id, ReviewItem.last_reviewed_at >= day_start,
        ReviewItem.last_reviewed_at <= timestamp,
    ).limit(1))
    practiced_today = db.scalar(select(WordReview.id).where(
        WordReview.user_id == user_id, WordReview.created_at >= day_start,
        WordReview.created_at <= timestamp,
    ).limit(1))
    return TodayOut(date=day, generated_at=timestamp, total=total,
                    estimated_minutes=sum(item.estimated_minutes for item in categories.values()),
                    completed=total == 0 and bool(completed_ids or reviewed_today or practiced_today),
                    **categories)


@router.post("/knowledge/{point_id}/complete", response_model=OK, deprecated=True,
             description=entry_compat.DESCRIPTION + " 仅保留旧已回顾标记，不写计划完成账。",
             dependencies=[Depends(entry_compat.compatibility_headers)])
def complete_knowledge(point_id: str, db: Session = Depends(get_db)):
    point = owned(db, KnowledgePoint, point_id)
    db.execute(insert(TodayKnowledgeCompletion).values(
        user_id=point.user_id, date=today_date(now()), knowledge_point_id=point.id,
    ).on_conflict_do_nothing())
    db.commit()
    return OK()
