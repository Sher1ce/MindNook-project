"""复域：目标派生与稳定分组；周测独立于通用考试锁。"""
from contextlib import contextmanager
from datetime import datetime, timedelta
from math import ceil
import random

from fastapi import HTTPException
from sqlalchemy import select, text

from ...models import WordGoal, WordLearningSession, WordPlanDay, WordStageQuiz, WordTaskCompletion, UserWord, now
from . import wordbook

GROUP_SIZE = 10
STAGE_THRESHOLD = 10


def today():
    return (now() + timedelta(hours=8)).date()


@contextmanager
def transaction(db):
    """SQLite writer reservation precedes reads; retries observe committed receipts.

    No process-local locks: concurrent requests/processes share the DB lock.
    PostgreSQL uses a per-user advisory transaction lock at router entry.
    """
    try:
        if db.bind.dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


def lock_user(db, user_id):
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": "word:" + user_id})


def owned(db, model, identity, user_id):
    row = db.scalar(select(model).where(model.id == identity, model.user_id == user_id))
    if row is None:
        raise HTTPException(404, "未找到单词目标或会话")
    return row


def goal_out(goal):
    return {k: getattr(goal, k) for k in (
        "id", "book", "target_per_week", "start_date", "deadline", "status", "created_at")}


def create_goal(db, user_id, body):
    # One current goal; old sessions and completion history remain attributable.
    for goal in db.scalars(select(WordGoal).where(WordGoal.user_id == user_id, WordGoal.status == "active")):
        goal.status = "paused"
    goal = WordGoal(user_id=user_id, **body.model_dump())
    db.add(goal)
    db.flush()
    return goal_out(goal)


def quota(goal, day):
    return (ceil(goal.target_per_week / 5) if goal.status == "active" and day.weekday() < 5
            and day >= goal.start_date and (goal.deadline is None or day <= goal.deadline) else 0)


def candidates(db, user_id, goal, day):
    items = {r.word: r for r in db.scalars(select(UserWord).where(UserWord.user_id == user_id))}
    # Previously completed words rotate out; due reviews may deliberately return.
    completed = set()
    for row in db.scalars(select(WordLearningSession).where(
            WordLearningSession.user_id == user_id, WordLearningSession.kind == "group",
            WordLearningSession.stage == "finished", WordLearningSession.date <= day)):
        completed.update(row.words)
    entries = [e for e in wordbook.load_words().values()
               if goal.book.lower() in e.get("levels", []) and e.get("translation")]

    def is_due(item):
        return item is not None and (item.due_at + timedelta(hours=8)).date() <= day

    entries = [e for e in entries if (e["word"] not in items or items[e["word"]].status != "mastered")
               and (e["word"] not in completed or is_due(items.get(e["word"])))]
    return sorted(entries, key=lambda e: (not is_due(items.get(e["word"])),
                  items[e["word"]].due_at if is_due(items.get(e["word"])) else datetime.max,
                  wordbook.frequency(e)))


def day_words(db, user_id, goal, day):
    row = db.scalar(select(WordPlanDay).where(WordPlanDay.user_id == user_id,
                    WordPlanDay.goal_id == goal.id, WordPlanDay.date == day))
    if row is None:
        words = [e["word"] for e in candidates(db, user_id, goal, day)[:quota(goal, day)]]
        row = WordPlanDay(user_id=user_id, goal_id=goal.id, date=day, words=words)
        db.add(row)
        db.flush()
    return row.words


def words_out(db, user_id, words):
    examples = wordbook.resolve_examples_batch(db, user_id, words)
    return [dict(wordbook.entry_out(w, examples=examples[w]), word_id=w) for w in words]


def weekly(db, user_id, goal, day):
    week = day - timedelta(days=day.weekday())
    stage = db.scalar(select(WordStageQuiz).where(WordStageQuiz.user_id == user_id,
                      WordStageQuiz.goal_id == goal.id, WordStageQuiz.week_start == week))
    if stage is None and day <= today():
        done = list(db.scalars(select(WordTaskCompletion).where(WordTaskCompletion.user_id == user_id,
                    WordTaskCompletion.goal_id == goal.id, WordTaskCompletion.date >= week,
                    WordTaskCompletion.date <= day)))
        if sum(r.words_done for r in done) >= min(STAGE_THRESHOLD, goal.target_per_week):
            words = []
            for row in db.scalars(select(WordLearningSession).where(WordLearningSession.user_id == user_id,
                    WordLearningSession.goal_id == goal.id, WordLearningSession.kind == "group",
                    WordLearningSession.stage == "finished", WordLearningSession.date >= week,
                    WordLearningSession.date <= day).order_by(WordLearningSession.date, WordLearningSession.group_index)):
                words.extend(w for w in row.words if w not in words)
            if words:
                from .word_sessions import make_questions
                sampled = random.SystemRandom().sample(words, min(10, len(words)))
                session = WordLearningSession(user_id=user_id, goal_id=goal.id, date=week,
                    group_index=-1, kind="stage_quiz", stage="choice", words=sampled,
                    questions=make_questions(sampled))
                db.add(session)
                db.flush()
                stage = WordStageQuiz(user_id=user_id, goal_id=goal.id, week_start=week, quiz_id=session.id)
                db.add(stage)
                db.flush()
    if stage is None:
        return None
    return dict(id=stage.id, quiz_id=stage.quiz_id, week_start=week, status=stage.status,
                kind="lesson", locks_qa=False, locks_visualization=False)


def plan(db, user_id, day):
    goal = db.scalar(select(WordGoal).where(WordGoal.user_id == user_id,
                     WordGoal.status == "active").order_by(WordGoal.created_at.desc()).limit(1))
    if goal is None:
        return dict(goal=None, daily_quota=0, done=dict(words_done=0, groups_done=0), groups=[], stage_quiz=None)
    completion = db.scalar(select(WordTaskCompletion).where(WordTaskCompletion.user_id == user_id,
                           WordTaskCompletion.goal_id == goal.id, WordTaskCompletion.date == day))
    sessions = {s.group_index: s for s in db.scalars(select(WordLearningSession).where(
        WordLearningSession.user_id == user_id, WordLearningSession.goal_id == goal.id,
        WordLearningSession.date == day, WordLearningSession.kind == "group"))}
    words = day_words(db, user_id, goal, day) if quota(goal, day) else []
    groups = []
    for start in range(0, len(words), GROUP_SIZE):
        index = start // GROUP_SIZE
        session = sessions.get(index)
        groups.append(dict(index=index, words=words_out(db, user_id, words[start:start + GROUP_SIZE]),
                           state=session.stage if session else "pending", session_id=session.id if session else None))
    return dict(goal=goal_out(goal), date=day, daily_quota=quota(goal, day),
                done=dict(words_done=completion.words_done if completion else 0,
                          groups_done=completion.groups_done if completion else 0), groups=groups,
                stage_quiz=weekly(db, user_id, goal, day))
