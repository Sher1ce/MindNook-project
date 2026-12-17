"""教域 R7：全日预算、SRS 配额、模式与义务合并；GET 始终只读。"""
from collections import defaultdict, deque
from datetime import timezone

from sqlalchemy import func, select

from ...models import (
    Course, Document, KnowledgePoint, LearningEvent, LectureBlock,
    MistakeState, Question, ReviewItem, Subject, UserSettings, UserWord, now,
)
from . import daily_plan as legacy
from ..review.due_service import KIND_RANK, KINDS, scan_due
from ..knowledge.mastery_policy import level_index, progress_percent
from ..knowledge.profile import plan_preferences
from ..review.srs import next_slot, review_date


def merge_legacy_due(reviews, redos):
    """旧策略原样保留，供关闭开关的构建调用。"""
    by_question = {}
    for task in reviews:
        for ref in task.question_refs:
            if ref.get("question_key"):
                by_question.setdefault(str(ref["question_key"]), task)
    remaining = []
    for task in redos:
        key = next((ref.get("question_key") for ref in task.question_refs
                    if ref.get("question_key")), None)
        target = by_question.get(str(key)) if key else None
        if target is None:
            remaining.append(task)
            continue
        target.reason = legacy._reason(target.reason.rstrip("。")
            + "；本条订正也到了复做时间，完成后一并提交复做核验")
        for ref in task.question_refs:
            if ref not in target.question_refs:
                target.question_refs.append(ref)
        if task.due_at is not None and (target.due_at is None or task.due_at < target.due_at):
            target.due_at = task.due_at
    return reviews, remaining


def _note(identifier, code, minutes=None, reason=None, subject_id=None, due_ids=None, course_id=None):
    return {**legacy.deferred(identifier, code, minutes, reason or code),
            "subject_id": subject_id, "course_id": course_id, "due_ids": due_ids or [],
            "point_unmapped": code == "point_unmapped"}


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _source(db, user_id, question=None, block=None):
    source = legacy._question_source_or_block(db, question, block)
    doc = db.get(Document, source["doc_id"]) if source else None
    if doc is None or doc.user_id != user_id or doc.status in {"deleted", "archived", "disabled", "failed"}:
        return None
    return source


def _obligation(due, ref_id, question_key, slot=None, cycle=None):
    return {"due_id": due.id, "kind": due.kind, "ref_id": ref_id,
            "question_key": question_key, "slot": slot, "cycle": cycle}


def _source_id(due):
    identifier = due.id.split(":", 1)[1]
    return identifier.rsplit(":", 1)[0] if due.kind == "mistake_redo" else identifier


def _candidate(db, due, user_id, day):
    point = db.get(KnowledgePoint, due.knowledge_point_id) if due.knowledge_point_id else None
    minutes = 3 if due.kind == "srs" else 4
    if point is None or point.user_id != user_id:
        return None, _note(due.id, "point_unmapped", minutes,
                           "到期事实缺少唯一知识点映射，请先校准", due.subject_id, [due.id])
    block = question = None
    identifier = _source_id(due)
    slot = cycle = None
    if due.kind == "srs":
        item = db.get(ReviewItem, identifier)
        question = db.get(Question, item.question_id)
        slot = next_slot(item, day)
        action_kind, kind = "review_item", "review"
        question_key = question.id
    elif due.kind == "mistake_redo":
        state = db.get(MistakeState, identifier)
        question = db.get(Question, state.question_id) if state.question_id else None
        block = db.get(LectureBlock, state.block_id) if state.block_id else None
        cycle = state.cycle or 1
        action_kind, kind = "mistake", "redo"
        question_key = state.question_id or f"block:{state.block_id}:{state.question_key}"
    else:
        event = db.get(LearningEvent, identifier)
        detail = event.detail or {}
        block = db.get(LectureBlock, event.block_id or detail.get("block_id"))
        action_kind, kind = "retention_check", "retention"
        question_key = event.question_id or detail.get("question_id") or identifier
    if question is not None and question.user_id != user_id:
        return None, _note(due.id, "source_changed", minutes, subject_id=due.subject_id, due_ids=[due.id])
    if block is not None:
        course = db.get(Course, block.course_id)
        if course is None or course.user_id != user_id:
            block = None
    source = _source(db, user_id, question, block)
    if source is None:
        return None, _note(due.id, "source_missing", minutes,
                           "到期事实缺少可定位且属于当前用户的资料", due.subject_id, [due.id])
    stage = legacy.stage_of(point)
    subject_id = due.subject_id
    if subject_id is None and point.subject_id:
        subject = db.get(Subject, point.subject_id)
        if subject is not None and subject.user_id == user_id:
            subject_id = subject.id
    task = legacy.PlanTask(
        kind=kind, key=due.id, reason=f"{due.reason}：《{point.name}》", source=source,
        target_point=point.id, target_point_name=point.name, minutes=minutes,
        level=legacy.level_of(stage), stage=stage, subject_id=subject_id,
        block_id=block.id if block else None, course_id=block.course_id if block else None,
        lesson_id=block.lesson_id if block else None,
        question_refs=[{"kind": action_kind, "id": identifier, "question_key": question_key}],
        day=day, user_id=user_id,
    ).snapshot()
    task.update(token_version=2, due_at=due.due_at, due_ids=[due.id],
                action={"kind": action_kind, "ref_id": identifier}, slot=slot, cycle=cycle,
                obligations=[_obligation(due, identifier, question_key, slot, cycle)],
                action_refs=[], point_unmapped=False, priority=due.priority)
    return task, None


def quota_summary(db, user_id, day):
    settings = db.get(UserSettings, user_id)
    limit = settings.review_daily_quota if settings else 10
    used = int(db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == user_id, ReviewItem.last_review_date == day)) or 0)
    return {"limit": limit, "used": used, "remaining": max(0, limit - used), "retries": 0}


def _quota(tasks, summary, notes):
    groups = defaultdict(deque)
    admitted = [task for task in tasks if task["kind"] != "review"]
    for task in tasks:
        if task["kind"] == "review":
            groups[task["subject_id"]].append(task)
    remaining = summary["remaining"]
    while groups:
        for subject in list(groups):
            task = groups[subject].popleft()
            retry = task["slot"] > 1
            if retry or remaining > 0:
                admitted.append(task)
                remaining -= int(not retry)
            else:
                notes.append(_note(task["due_ids"][0], "quota", task["minutes"],
                                   "今日首次复习配额已用完", subject, task["due_ids"]))
            if not groups[subject]:
                del groups[subject]
    return admitted


def _merge(tasks):
    # 只按同一持久化 question_id 合并。块题键带 block_id，不会撞裸 question ID。
    reviews = {task["obligations"][0]["question_key"]: task
               for task in tasks if task["kind"] == "review"}
    result = []
    for task in tasks:
        target = reviews.get(task["obligations"][0]["question_key"])
        if task["kind"] != "redo" or target is None:
            result.append(task)
            continue
        target["due_ids"].extend(task["due_ids"])
        target["question_refs"].extend(task["question_refs"])
        target["obligations"].extend(task["obligations"])
        target["minutes"] = max(target["minutes"], task["minutes"])
        target["cycle"] = task["cycle"]
        target["reason"] = legacy._reason(target["reason"] + "；同时进行订正后的复做核验")
        target["due_at"] = min(target["due_at"], task["due_at"])
        target["priority"] = max(target["priority"], task["priority"])
    return result


def _wrap(task):
    snapshot = task.snapshot()
    kind = task.kind
    ref_id = task.block_id or task.question_refs[0]["id"]
    question_key = task.block_id if kind == "watch" else task.question_refs[0]["question_key"]
    obligations = [{"kind": kind, "ref_id": ref_id,
                    "question_key": ref.get("question_key") or ref.get("id"),
                    "due_id": task.key, "slot": None, "cycle": None}
                   for ref in task.question_refs]
    if not obligations:
        obligations = [{"kind": kind, "ref_id": ref_id, "question_key": question_key,
                        "due_id": task.key, "slot": None, "cycle": None}]
    snapshot.update(token_version=2, due_ids=[], action_refs=[], slot=None, cycle=None,
                    action={"kind": "lesson", "ref_id": ref_id} if task.block_id else None,
                    point_unmapped=False,
                    obligations=obligations)
    return snapshot


def _words(db, user_id, timestamp, mode):
    words = list(db.scalars(select(UserWord).where(UserWord.user_id == user_id).order_by(
        UserWord.due_at, UserWord.word)))
    due, recommendations = [], []
    for word in words:
        is_due = _utc(word.due_at) <= _utc(timestamp) and word.status != "mastered"
        if not is_due and (mode != "cram" or not word.wrong_count):
            continue
        score = round(0.6 * (100 - word.mastery) + 0.4 * min(word.wrong_count, 5) / 5 * 100, 1)
        task = {"kind": "word", "token_version": 2, "reason": f"{word.word} 生词复习"
                + ("已到期" if is_due else f"；冲刺推荐，优先分 {score}"),
                "source": None, "target_point": None, "minutes": 1,
                "level": None, "stage": None, "target_stage": None,
                "due_at": _utc(word.due_at).isoformat().replace("+00:00", "Z") if is_due else None,
                "subject_id": None, "due_ids": [], "question_refs": [], "action_refs": [],
                "action": {"kind": "word", "ref_id": word.id}, "slot": None, "cycle": None,
                "point_unmapped": False,
                "obligations": [{"kind": "word", "ref_id": word.id, "question_key": word.word,
                                 "due_id": f"word:{word.id}", "slot": None, "cycle": None}],
                "recommendation_score": score}
        (due if is_due else recommendations).append(task)
    recommendations.sort(key=lambda task: (-task["recommendation_score"], task["action"]["ref_id"]))
    return due, recommendations


def _cram_practices(db, user_id, day, exclude):
    points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == user_id)))
    def score(point):
        return (0.4 * (100 - progress_percent(point)) + 0.3 * (point.importance / 5 * 100)
                + 0.3 * min(point.wrong_count or 0, 5) / 5 * 100)
    tasks = []
    for point in sorted(points, key=lambda point: (-score(point), point.id)):
        if point.id in exclude or (level_index(point) >= 4 and not point.wrong_count):
            continue
        stage = legacy.stage_of(point)
        questions = legacy.practice_questions(db, point, legacy.level_of(stage), limit=1)
        source = _source(db, user_id, questions[0]) if questions else None
        if not source:
            continue
        task = legacy.PlanTask(
            kind="practice", key=f"weak:{point.id}", reason=f"冲刺薄弱点补练：{point.name}，优先分 {score(point):.1f}",
            source=source, target_point=point.id, target_point_name=point.name,
            minutes=4, level=legacy.level_of(stage), stage=stage, subject_id=point.subject_id,
            question_refs=[{"kind": "question", "id": questions[0].id, "question_key": questions[0].id}],
            day=day, user_id=user_id)
        wrapped = _wrap(task)
        wrapped["recommendation_score"] = score(point)
        tasks.append(wrapped)
    return tasks


def _identity(task, user_id, day):
    keys = sorted(f"{o['kind']}:{o['ref_id']}:{o.get('question_key') or ''}:{o.get('slot') or ''}:{o.get('cycle') or ''}"
                  for o in task["obligations"])
    return legacy.task_id_for(user_id, day, "v2", "|".join(keys))


def build_daily_plan(db, *, user_id, day=None, subject_id=None, course_id=None, mode="normal"):
    from .plan_completion import canonical_keys, read_completions
    timestamp = now()
    today = review_date(timestamp)
    day = day or today
    if day != today:
        raise legacy.error(422, "UNSUPPORTED_PLAN_DAY", "R7 仅支持当前学习日")
    if mode not in {"normal", "cram"}:
        raise legacy.error(422, "INVALID_PLAN_MODE", "计划模式无效")
    for model, identifier in ((Subject, subject_id), (Course, course_id)):
        if identifier is not None:
            row = db.get(model, identifier)
            if row is None or row.user_id != user_id:
                raise legacy.error(404, "NOT_FOUND", "未找到指定记录")
    budget, subject_id = plan_preferences(db, user_id, day, subject_id)
    completions = read_completions(db, user_id, day)
    done_keys = set().union(*(canonical_keys(row.task_snapshot or {}) for row in completions))
    completed = sum(max(0, row.minutes) for row in completions)
    remaining = max(0, budget - completed)
    scan = scan_due(db, user_id, as_of=timestamp)
    counts = {kind: sum(due.kind == kind for due in scan.items) for kind in KINDS}
    notes, candidates = [], []
    blocked = {issue["source_id"] for issue in scan.issues if issue["reason_code"] != "invalid_schedule"}
    for issue in scan.issues:
        notes.append(_note(issue["source_id"], "source_changed" if issue["reason_code"] == "source_mismatch"
                           else issue["reason_code"], subject_id=issue["subject_id"]))
    for due in scan.items:
        if _source_id(due) in blocked:
            continue
        task, note = _candidate(db, due, user_id, day)
        if note:
            notes.append(note)
        elif not canonical_keys(task) & done_keys:
            candidates.append(task)
    quota = quota_summary(db, user_id, day)
    quota["retries"] = sum(task["kind"] == "review" and task["slot"] > 1 for task in candidates)
    candidates = _merge(_quota(candidates, quota, notes))
    candidates.sort(key=lambda task: (
        -task["priority"] if mode == "cram" else 0, task["due_at"],
        KIND_RANK[task["obligations"][0]["kind"]], task["due_ids"][0]))
    groups = [[task] for task in candidates]
    used = {task["target_point"] for task in candidates}
    if mode == "normal":
        pair, pair_notes = legacy.lesson_pair(db, user_id, day)
        notes.extend({**note, "subject_id": pair[0].subject_id if pair else None,
                      "course_id": pair[0].course_id if pair else None, "due_ids": []}
                     for note in pair_notes)
        if pair:
            groups.append([_wrap(task) for task in pair])
            used.update(task.target_point for task in pair)
    words, word_recommendations = _words(db, user_id, timestamp, mode)
    groups.extend([task] for task in words)
    if mode == "normal":
        extra, _ = legacy.weak_point_practice(db, user_id, day, exclude=used)
        if extra:
            groups.append([_wrap(extra)])
    else:
        recommendations = _cram_practices(db, user_id, day, used) + word_recommendations
        recommendations.sort(key=lambda task: (-task["recommendation_score"],
                                               task["obligations"][0]["ref_id"]))
        groups.extend([task] for task in recommendations)
    pending = []
    global_remaining = remaining
    for group in groups:
        group = [task for task in group if not canonical_keys(task) & done_keys]
        if not group:
            continue
        required = sum(task["minutes"] for task in group)
        # Preserve the all-day accounting independently of scoped allocation.
        if required <= global_remaining:
            global_remaining -= required
        if subject_id is not None and group[0].get("subject_id") != subject_id:
            continue
        if required > remaining:
            notes.append(_note(_identity(group[0], user_id, day), "budget", required,
                               f"整组需要 {required} 分钟，今日剩余 {remaining} 分钟",
                               group[0].get("subject_id"), [due for task in group for due in task["due_ids"]],
                               group[0].get("course_id")))
            continue
        remaining -= required
        for task in group:
            identifier = _identity(task, user_id, day)
            pending.append({"id": identifier, **task, "status": "pending", "completed_minutes": None,
                            "task_token": legacy.sign_task(user_id, day, identifier, task["minutes"], task)})
    restored = [{"id": row.task_id, **(row.task_snapshot or {}), "task_token": None,
                 "status": "completed", "minutes": row.minutes, "completed_minutes": row.minutes}
                for row in completions]
    total = budget - min(global_remaining, remaining) if completed <= budget else completed
    tasks = [task for task in restored + pending if legacy._kept(task, subject_id, course_id)]
    global_notes = [note for note in notes if note.get("subject_id") is None]
    if subject_id is not None or course_id is not None:
        notes = [note for note in notes if note.get("subject_id") is not None
                 and (subject_id is None or note["subject_id"] == subject_id)
                 and (course_id is None or note.get("course_id") == course_id)]
    return {"day": day.isoformat(), "timezone": legacy.TIMEZONE, "mode": mode,
            "generated_at": _utc(timestamp).isoformat().replace("+00:00", "Z"), "policy_version": "r7-v1",
            "minutes_budget": budget, "total_minutes": total, "completed_minutes": completed,
            "remaining_minutes": max(0, budget - completed), "unallocated_minutes": max(0, budget - total),
            "due_counts": counts, "review_quota": quota, "tasks": tasks, "deferred": notes,
            "repair_summary": {"global_count": len(global_notes)}}
