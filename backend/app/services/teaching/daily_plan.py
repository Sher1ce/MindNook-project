"""T41 / B2 每日任务理由链：可解释、可定位、受预算与学习顺序约束。

硬约束（服务端强制，客户端不能改）：
* 所有任务合计 ≤ `profile.daily_minutes`（预算不足整组延期，不截断来源、不强缩分钟）。
* 新授按 watch + practice 原子组入队，装不下整组就整组延期。
* 到期复习优先，其次已到 redo_at 的复做，再选当前课时的新授，最后薄弱点补练。
* 档位准入：没接触过/见过 → basic；能跟做 → guided；能独立做及以上 → variant；
  点未校准时按最低档安全排题。
* 来源只取已核实的 chunk / 物理页标记；缺来源不输出任务，进 deferred 说明原因。
* 任务分钟由服务端按任务级别与材料长度估算，并写入签名 task_token；GET 预览不写库。

`/learning/plan` 与 `/learning/suggest` 共用 `resolve_learning_target`，保证“当前课时”
一致；学科过滤先于预算分配，全日汇总独立计算。
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models import (
    DailyTaskCompletion, IdempotentRequest, now,
)
from ..knowledge.profile import plan_preferences
from ..review.srs import review_date

from .daily_plan_tasks import (  # noqa: F401
    BEIJING, DEFAULT_SECRET, DIFFICULTY_LEVEL, LEVEL_DIFFICULTIES, LEVEL_OF_STAGE,
    LEVEL_RANK, MAX_PRACTICE_QUESTIONS, MAX_REASON, REDO_MINUTES, REVIEW_MINUTES,
    TIMEZONE, WATCH_MINUTES, PlanTask, _block_questions_for_level, _has_earlier_unfinished,
    _iso, _merge_due, _question_source_or_block, _questions_of_block, _reason, _secret,
    _snapshot_hash, _usable_source, allowed_difficulties, block_point, deferred, error,
    lesson_pair, lesson_prerequisites, level_of, practice_questions, primary_point,
    question_fits, read_task_token, redo_tasks, review_tasks, sign_task, stage_of,
    task_id_for, unmet_prerequisites, weak_point_practice,
)
# ---------------------------------------------------------------------------
# 计划组装
# ---------------------------------------------------------------------------

def build_daily_plan(db: Session, *, user_id: str, day: date | None = None,
                     subject_id: str | None = None,
                     course_id: str | None = None, mode: str = "normal") -> dict:
    if get_settings().r7_plan_enabled:
        from .plan_policy import build_daily_plan as build_r7
        return build_r7(db, user_id=user_id, day=day, subject_id=subject_id,
                        course_id=course_id, mode=mode)
    timestamp = now()
    day = day or review_date(timestamp)
    budget, subject_id = plan_preferences(db, user_id, day, subject_id)
    completions = list(db.scalars(select(DailyTaskCompletion).where(
        DailyTaskCompletion.user_id == user_id, DailyTaskCompletion.day == day,
    ).order_by(DailyTaskCompletion.completed_at, DailyTaskCompletion.task_id)))
    completed_ids = {row.task_id for row in completions}
    from .plan_completion import canonical_keys
    completed_keys = set().union(*(canonical_keys(row.task_snapshot or {}) for row in completions))
    completed_minutes = sum(max(0, row.minutes) for row in completions)
    remaining = max(0, budget - completed_minutes)

    deferred_rows: list[dict] = []
    reviews, review_notes = review_tasks(db, user_id, day, timestamp)
    deferred_rows.extend(review_notes)
    redos, redo_notes = redo_tasks(db, user_id, day, timestamp)
    deferred_rows.extend(redo_notes)
    reviews, redos = _merge_due(reviews, redos)
    due = sorted(reviews + redos, key=lambda task: (
        task.due_at or timestamp, 0 if task.kind == "review" else 1, task.key))

    groups: list[list[PlanTask]] = [[task] for task in due]
    course_tasks, course_notes = lesson_pair(db, user_id, day)
    deferred_rows.extend(course_notes)
    if course_tasks:
        groups.append(course_tasks)
    used_points = {task.target_point for task in due}
    used_points.update(task.target_point for task in course_tasks)
    extra, _ = weak_point_practice(db, user_id, day, exclude=used_points)
    if extra is not None:
        groups.append([extra])

    pending: list[dict] = []
    global_remaining = remaining
    for group in groups:
        # 已完成的任务从候选里剔除（不重复扣分钟）；配对里剩一半时另一半仍然保留。
        identifiers = [task_id_for(user_id, day, task.kind, task.key) for task in group]
        open_tasks = [task for task, identifier in zip(group, identifiers)
                      if identifier not in completed_ids and not canonical_keys(task.snapshot()) & completed_keys]
        if not open_tasks:
            continue
        required = sum(task.minutes for task in open_tasks)
        # Preserve the all-day accounting independently of scoped allocation.
        if required <= global_remaining:
            global_remaining -= required
        if subject_id is not None and open_tasks[0].subject_id != subject_id:
            continue
        if required > remaining:
            deferred_rows.append(deferred(
                identifiers[0], "budget", required,
                f"这组任务需要 {required} 分钟，今日剩余 {remaining} 分钟装不下，整组顺延"))
            continue
        remaining -= required
        pending.extend(task.out() for task in open_tasks)

    restored = []
    for row in completions:
        snapshot = dict(row.task_snapshot or {})
        task = {"id": row.task_id, **snapshot}
        task["task_token"] = None
        task["status"] = "completed"
        task["completed_minutes"] = row.minutes
        task.setdefault("minutes", row.minutes)
        restored.append(task)
    # 分钟汇总是全日口径：学科候选独立分配，已完成分钟始终全局扣除。
    total_minutes = budget - min(global_remaining, remaining) if completed_minutes <= budget else completed_minutes
    tasks = restored + pending
    tasks, deferred_rows = _filter(tasks, deferred_rows, subject_id, course_id)
    return {
        "day": day.isoformat(), "timezone": TIMEZONE,
        "minutes_budget": budget, "total_minutes": total_minutes,
        "completed_minutes": completed_minutes,
        "remaining_minutes": max(0, budget - completed_minutes),
        "tasks": tasks, "deferred": deferred_rows,
    }


def _kept(task: dict, subject_id: str | None, course_id: str | None) -> bool:
    if subject_id is not None and task.get("subject_id") != subject_id:
        return False
    if course_id is not None and task.get("course_id") != course_id:
        return False
    return True


def _filter(tasks: list[dict], deferred_rows: list[dict],
            subject_id: str | None, course_id: str | None) -> tuple[list[dict], list[dict]]:
    if subject_id is None and course_id is None:
        return tasks, deferred_rows
    return [task for task in tasks if _kept(task, subject_id, course_id)], deferred_rows


# ---------------------------------------------------------------------------
# 完成记账
# ---------------------------------------------------------------------------

def _completed_minutes(db: Session, user_id: str, day: date) -> int:
    from sqlalchemy import func
    return int(db.scalar(select(func.coalesce(func.sum(DailyTaskCompletion.minutes), 0)).where(
        DailyTaskCompletion.user_id == user_id, DailyTaskCompletion.day == day)) or 0)


def _claim(db: Session, user_id: str, key: str):
    return db.scalar(select(IdempotentRequest).where(
        IdempotentRequest.user_id == user_id, IdempotentRequest.scope == "plan_complete",
        IdempotentRequest.key == key))


def complete_task(db: Session, *, user_id: str, task_id: str, task_token: str,
                  idempotency_key: str = "") -> dict:
    payload = read_task_token(task_token)
    if payload.get("t") != task_id:
        raise error(422, "INVALID_TOKEN", "任务令牌与任务 ID 不一致")
    # SQLite 默认的 DEFERRED 事务在并发记账时可能双双读到旧预算；
    # 先拿写锁把「查当日已用分钟 + 插入完成行」串行化。
    if not db.in_transaction():
        try:
            db.execute(text("BEGIN IMMEDIATE"))
        except OperationalError:
            raise error(409, "BUDGET_EXCEEDED", "今日记账正在被并发处理，请稍后重试")
    if payload.get("u") != user_id:
        raise error(422, "INVALID_TOKEN", "任务令牌不属于当前用户")
    try:
        day = date.fromisoformat(str(payload.get("d")))
    except (TypeError, ValueError):
        raise error(422, "INVALID_TOKEN", "任务令牌日期不合法")
    today = review_date(now())
    if day != today:
        raise error(422, "INVALID_TOKEN", "任务令牌已跨日失效，请重新获取计划")
    try:
        minutes = int(payload.get("m"))
    except (TypeError, ValueError):
        raise error(422, "INVALID_TOKEN", "任务令牌分钟数不合法")
    if minutes <= 0:
        raise error(422, "INVALID_TOKEN", "任务令牌分钟数不合法")
    snapshot = payload.get("s") if isinstance(payload.get("s"), dict) else {}
    if snapshot.get("id", task_id) != task_id:
        raise error(422, "INVALID_TOKEN", "任务令牌内容与任务不一致")
    key = (idempotency_key or "").strip() or None
    fingerprint = hashlib.sha256(json.dumps(
        {"task_id": task_id, "minutes": minutes}, sort_keys=True).encode("utf-8")).hexdigest()
    if key is not None:
        previous = _claim(db, user_id, key)
        if previous is not None:
            if previous.payload_hash != fingerprint:
                raise error(409, "IDEMPOTENCY_CONFLICT", "同一幂等键已用于不同的任务完成请求")
            if previous.response:
                return previous.response

    existing = db.get(DailyTaskCompletion, (user_id, day, task_id))
    if existing is not None:
        if existing.minutes != minutes:
            raise error(409, "IDEMPOTENCY_CONFLICT", "同一条任务已按不同分钟数记账")
        result = {"task_id": task_id, "completed_minutes": existing.minutes,
                  "remaining_minutes": max(0, _budget(db) - _completed_minutes(db, user_id, day))}
        _save_claim(db, user_id, key, fingerprint, result)
        db.commit()
        return result
    budget = _budget(db)
    done = _completed_minutes(db, user_id, day)
    if done + minutes > budget:
        raise error(409, "BUDGET_EXCEEDED",
                    f"今日已完成 {done} 分钟，再记 {minutes} 分钟会超过 {budget} 分钟预算")
    row = DailyTaskCompletion(
        user_id=user_id, day=day, task_id=task_id,
        minutes=minutes, task_snapshot=snapshot, completed_at=now(),
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.get(DailyTaskCompletion, (user_id, day, task_id))
        if existing is None:
            raise error(409, "BUDGET_EXCEEDED", "同一条任务正在被并发完成，请重试")
        return {"task_id": task_id, "completed_minutes": existing.minutes,
                "remaining_minutes": max(0, budget - _completed_minutes(db, user_id, day))}
    done += minutes
    result = {"task_id": task_id, "completed_minutes": minutes,
              "remaining_minutes": max(0, budget - done)}
    _save_claim(db, user_id, key, fingerprint, result)
    db.commit()
    return result


def _budget(db: Session) -> int:
    from ..platform.auth_context import current_user_id
    return plan_preferences(db, current_user_id(), review_date(now()), None)[0]


def _save_claim(db: Session, user_id: str, key: str | None, fingerprint: str,
                response: dict) -> None:
    if key is None:
        return
    from ...models import new_id
    db.add(IdempotentRequest(
        user_id=user_id, scope="plan_complete", key=key, payload_hash=fingerprint,
        token=new_id(), status="completed", response=response,
        lease_expires_at=now() + timedelta(minutes=15),
    ))
