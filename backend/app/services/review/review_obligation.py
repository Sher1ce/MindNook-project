"""Use the R7 Beijing-day SRS slot for cross-entry review receipts."""
from ..teaching.daily_plan import error, sign_task
from ..teaching.plan_execution import check_review_quota, token_payload
from .review_queue import is_due
from .srs import next_slot, review_date


def token_for(item, timestamp):
    day = review_date(timestamp)
    return sign_task(item.user_id, day, f"review:{item.id}", 1, {
        "kind": "review_slot", "token_version": 2, "question_key": item.question_id,
        "slot": next_slot(item, day), "due_at": item.due_at.isoformat(),
    })


def slot_for_request(item, body, stamp):
    day = review_date(stamp)
    due = None
    slot = next_slot(item, day) if is_due(item, stamp) else None
    if body.review_token is not None:
        _, _, snapshot = token_payload(item.user_id, f"review:{item.id}", body.review_token)
        if snapshot.get("kind") != "review_slot" or snapshot.get("question_key") != item.question_id:
            raise error(422, "ACTION_MISMATCH", "复习令牌与题目不一致")
        slot, due = snapshot.get("slot"), snapshot.get("due_at")
        if slot not in (1, 2) or not isinstance(due, str):
            raise error(422, "INVALID_TOKEN", "复习令牌轮次或排期不正确")
    if body.plan_context is not None:
        _, _, plan = token_payload(item.user_id, body.plan_context.task_id, body.plan_context.task_token)
        action = plan.get("action")
        legacy_refs = plan.get("question_refs") or []
        legacy_match = action is None and plan.get("token_version") != 2 and any(
            ref.get("kind") == "review_item" and ref.get("id") == item.id
            and ref.get("question_key") == item.question_id for ref in legacy_refs
        )
        if action != {"kind": "review_item", "ref_id": item.id} and not legacy_match:
            raise error(422, "ACTION_MISMATCH", "执行对象与计划任务不一致")
        if plan.get("token_version") == 2:
            plan_slot = plan.get("slot")
            if plan_slot not in (1, 2):
                raise error(422, "INVALID_TOKEN", "计划复习轮次不正确")
            if body.review_token is not None and slot != plan_slot:
                raise error(422, "ACTION_MISMATCH", "复习令牌与计划轮次不一致")
            slot = plan_slot
        else:
            slot = 1
    return day, slot, due


def require_due(db, item, day, slot, due, stamp):
    if (slot != next_slot(item, day) or not is_due(item, stamp)
            or (due is not None and due != item.due_at.isoformat())):
        raise error(409, "SOURCE_CHANGED", "复习排期已改变，请刷新后重试")
    check_review_quota(db, item.user_id, item, day)


def receipt_key(item, day, slot):
    return f"{day}:srs:{item.id}:{slot}"
