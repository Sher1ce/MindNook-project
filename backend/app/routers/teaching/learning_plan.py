"""教域：唯一每日计划入口、签名详情和完成记账。"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...schemas import DailyPlanOut, PlanTaskCompleteIn, PlanTaskCompleteOut
from ...schemas.review import LegacyDailyPlanOut
from ...services.teaching import daily_plan, plan_completion
from ...services.platform.auth_context import current_user_id

router = APIRouter(tags=["学习闭环"])

# 关闭策略开关时保持原序列化合同，包括原有默认字段。
V1_PLAN = {"day", "timezone", "minutes_budget", "total_minutes", "completed_minutes",
           "remaining_minutes", "tasks", "deferred"}


@router.get("/learning/plan", response_model=DailyPlanOut, response_model_exclude_unset=True)
def get_daily_plan(day: date | None = Query(None), subject_id: str | None = None,
                   course_id: str | None = None, mode: Literal["normal", "cram"] = "normal",
                   db: Session = Depends(get_db)):
    result = daily_plan.build_daily_plan(
        db, user_id=current_user_id(), day=day,
        subject_id=subject_id, course_id=course_id, mode=mode)
    if not get_settings().r7_plan_enabled:
        # v2 restored word/retention snapshots remain readable on rollback.
        if all(task["kind"] in {"watch", "practice", "review", "redo"} for task in result["tasks"]):
            return LegacyDailyPlanOut.model_validate(result).model_dump(mode="json")
        result = DailyPlanOut.model_validate(result).model_dump(mode="json")
        return {key: value for key, value in result.items() if key in V1_PLAN}
    return result


@router.get("/learning/plan/tasks/{task_id}/content")
def get_plan_content(task_id: str, task_token: str = Header("", alias="X-Plan-Task-Token"),
                     db: Session = Depends(get_db)):
    return plan_completion.task_content(
        db, user_id=current_user_id(), task_id=task_id, task_token=task_token)


def _complete(db, task_id, body):
    result = plan_completion.complete_task(
        db, user_id=current_user_id(), task_id=task_id,
        task_token=body.task_token, idempotency_key=body.idempotency_key,
        action_refs=[ref.model_dump() for ref in body.action_refs])
    payload = daily_plan.read_task_token(body.task_token)
    if payload.get("s", {}).get("token_version") != 2:
        return {key: result[key] for key in ("task_id", "completed_minutes", "remaining_minutes")}
    return result


@router.post("/learning/plan/tasks/{task_id}/complete", response_model=PlanTaskCompleteOut,
             response_model_exclude_unset=True)
def complete_plan_task(task_id: str, body: PlanTaskCompleteIn, db: Session = Depends(get_db)):
    return _complete(db, task_id, body)


class PlanCompleteIn(PlanTaskCompleteIn):
    task_id: str


@router.post("/learning/plan/complete", response_model=PlanTaskCompleteOut,
             response_model_exclude_unset=True)
def complete_plan(body: PlanCompleteIn, db: Session = Depends(get_db)):
    return _complete(db, body.task_id, body)
