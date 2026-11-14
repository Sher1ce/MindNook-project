"""Subject-balanced review queues and the shared Beijing study-day quota."""
from collections import defaultdict, deque

from sqlalchemy import and_, func, select
from sqlalchemy.orm import aliased

from ..config import get_settings
from ..models import Chapter, Document, Question, ReviewItem, Subject, UserSettings, now
from .srs import review_date


def quota_for(db):
    settings = db.get(UserSettings, get_settings().default_user_id)
    return settings.review_daily_quota if settings else 10


def reviewed_today(db, timestamp):
    return db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == get_settings().default_user_id,
        ReviewItem.last_review_date == review_date(timestamp),
    ))


def review_rows(db, subject_id=None):
    user_id = get_settings().default_user_id
    source = aliased(Document)
    chapter = aliased(Chapter)
    doc_chapter = aliased(Chapter)
    subject_key = func.coalesce(chapter.subject_id, source.subject_id, doc_chapter.subject_id)
    query = select(ReviewItem, Question, Subject.id, Subject.name).join(
        Question, Question.id == ReviewItem.question_id,
    ).outerjoin(chapter, and_(chapter.id == Question.chapter_id, chapter.user_id == user_id)).outerjoin(
        source, and_(source.id == func.coalesce(Question.source_document_id, ReviewItem.document_id),
                     source.user_id == user_id),
    ).outerjoin(doc_chapter, and_(doc_chapter.id == source.chapter_id, doc_chapter.user_id == user_id)).outerjoin(
        Subject, and_(Subject.id == subject_key, Subject.user_id == user_id),
    ).where(ReviewItem.user_id == user_id, Question.user_id == user_id)
    if subject_id is not None:
        query = query.where(Subject.id == subject_id)
    return db.execute(query.order_by(ReviewItem.due_at, ReviewItem.id)).all()


def is_due(item, timestamp):
    return item.due_at <= timestamp and not (
        item.last_review_date == review_date(timestamp) and item.reviews_today >= 2)


def due_queue(db, subject_id=None, quota=None, ignore_quota=False, timestamp=None):
    timestamp = timestamp or now()
    rows = [row for row in review_rows(db, subject_id) if is_due(row[0], timestamp)]
    return select_due_rows(db, rows, quota, ignore_quota, timestamp)


def select_due_rows(db, rows, quota=None, ignore_quota=False, timestamp=None):
    """Apply the legacy quota/subject rotation to already eligible due rows."""
    timestamp = timestamp or now()
    day = review_date(timestamp)
    remaining = max(0, (quota if quota is not None else quota_for(db)) - reviewed_today(db, timestamp))
    groups = defaultdict(deque)
    for row in rows:
        groups[row[2]].append(row)
    selected = []
    # Round-robin subjects, with earliest due items first within each subject.
    while groups:
        for key in list(groups):
            row = groups[key].popleft()
            retry = row[0].last_review_date == day
            if ignore_quota or retry or remaining > 0:
                selected.append(row)
                if not retry:
                    remaining -= 1
            if not groups[key]:
                del groups[key]
    return selected
