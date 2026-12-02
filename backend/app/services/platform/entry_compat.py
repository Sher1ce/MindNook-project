"""shared 域：R7 旧入口只读投影；不写完成账、排期或调用审计表。

today/cram 仅展示计划可表达的子集，不能用兼容条目数代表原始到期数。
review/retention 保留事实目录合同，不受计划的分钟预算或知识点映射门禁裁剪。
"""
import logging
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import Request, Response
from sqlalchemy import select

from ...config import get_settings
from .auth_context import current_user_id
from ...models import Course, KnowledgePoint, LearningEvent, LectureBlock, Question, ReviewItem, UserWord
from ...schemas import CramOut, ReviewOut
from ..review import due_service
from ..teaching import plan_policy
from ..materials.chapters import chapter_name
from ..knowledge.knowledge import merged_view, point_groups, points_out, question_refs
from ..knowledge.mastery_policy import is_weak, level_index, progress_percent
from ..review.review_queue import review_rows, select_due_rows
from ..review.srs import review_date
from ..review.wordbook import user_out

DESCRIPTION = "已弃用，推荐 /api/learning/plan。兼容结果不代表完整计划或原始到期数。"
LINK = '</api/learning/plan>; rel="successor-version"'
logger = logging.getLogger(__name__)


def compatibility_headers(request: Request, response: Response):
    """日志可按路径/模式计数旧调用；不记录题目、用户作答或写数据库。"""
    projection = get_settings().r7_compat_projection
    response.headers["Link"] = LINK
    if projection:
        response.headers["X-R7-View"] = "compat-projection"
    logger.info("r7_legacy_entry path=%s projection=%s due=%s", request.url.path,
                projection, request.query_params.get("due", "true"))


def review_due_rows(db, subject_id=None, quota=None, ignore_quota=False, timestamp=None):
    user_id = current_user_id()
    # Preserve the old empty-list behavior for an unknown subject filter.
    identifiers = {item.id.removeprefix("srs:") for item in due_service.due_reviews(
        db, user_id, kinds={"srs"}, as_of=timestamp)}
    rows = [row for row in review_rows(db, subject_id) if row[0].id in identifiers]
    return select_due_rows(db, rows, quota, ignore_quota, timestamp)


def serialize_reviews(db, rows, timestamp):
    """The original ReviewOut serializer, shared by legacy and projected GETs."""
    return [ReviewOut(
        id=item.id, question_id=item.question_id, document_id=item.document_id,
        difficulty=question.difficulty,
        stem=question.stem, type=question.type, options=question.options,
        chapter_id=question.chapter_id, chapter_name=chapter_name(db, question),
        subject_id=subject, subject_name=name, consecutive_correct=item.consecutive_correct,
        reviews_today=item.reviews_today if item.last_review_date == review_date(timestamp) else 0,
        correct_answer=question.answer, explanation=question.explanation,
        knowledge_points=question_refs(db, question),
        wrong_count=item.wrong_count, interval_days=item.interval_days, ease=item.ease,
        due_at=item.due_at, status=item.status,
    ) for item, question, subject, name in rows]


def retention_due(db, subject_id=None):
    user_id = current_user_id()
    facts = due_service.due_reviews(db, user_id, subject_id, kinds={"retention"})
    identifiers = [item.id.removeprefix("retention:") for item in facts]
    if not identifiers:
        return []
    # due_service retains broken-source facts for diagnostics. The old executor
    # requires an owned block/course, so these cannot become executable entries.
    rows = db.execute(select(LearningEvent, LectureBlock.id).join(
        LectureBlock, LectureBlock.id == LearningEvent.block_id,
    ).join(Course, Course.id == LectureBlock.course_id).where(
        LearningEvent.id.in_(identifiers), LearningEvent.user_id == user_id,
        Course.user_id == user_id,
    )).all()
    by_id = {event.id: (event, block_id) for event, block_id in rows}
    return [{"event_id": identifier, "block_id": by_id[identifier][1],
             "question": by_id[identifier][0].detail["question"],
             "due_at": datetime.fromisoformat(fact.due_at.replace("Z", "+00:00")).isoformat()}
            for fact in facts if (identifier := fact.id.removeprefix("retention:")) in by_id]


def _pending(plan):
    return [task for task in plan["tasks"] if task["status"] == "pending"]


def _owned_by_id(db, model, identifiers):
    if not identifiers:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(
        model.id.in_(identifiers), model.user_id == current_user_id()))}


def today(db):
    # Select the R7 policy explicitly: the compatibility flag can be rolled back
    # independently of the public plan endpoint's strategy flag.
    plan = plan_policy.build_daily_plan(db, user_id=current_user_id(), mode="normal")
    pending = _pending(plan)
    actions = [task.get("action") or {} for task in pending]
    reviews = _owned_by_id(db, ReviewItem, {a["ref_id"] for a in actions if a.get("kind") == "review_item"})
    questions = _owned_by_id(db, Question, {item.question_id for item in reviews.values()})
    words = _owned_by_id(db, UserWord, {a["ref_id"] for a in actions if a.get("kind") == "word"})
    points = _owned_by_id(db, KnowledgePoint, {task["target_point"] for task in pending
                                              if task["kind"] == "practice" and not task.get("pair_id")})
    categories = {key: {"count": 0, "estimated_minutes": 0, "entry_url": url, "items": []}
                  for key, url in (("reviews", "/review"), ("words", "/english?tab=words"),
                                   ("knowledge_points", "/knowledge"))}
    for task, action in zip(pending, actions):
        ref_id = action.get("ref_id")
        if task["kind"] == "review" and ref_id in reviews and reviews[ref_id].question_id in questions:
            key, identifier = "reviews", ref_id
            title = questions[reviews[ref_id].question_id].stem
            url = f"/review?item={quote(identifier, safe='')}"
        elif task["kind"] == "word" and ref_id in words:
            key, identifier = "words", words[ref_id].word
            title = identifier
            url = f"/english?tab=words&word={quote(identifier, safe='')}"
        elif task["kind"] == "practice" and not task.get("pair_id") and task["target_point"] in points:
            key, identifier = "knowledge_points", task["target_point"]
            title = points[identifier].name
            url = f"/knowledge?kp={quote(identifier, safe='')}"
        else:
            continue
        category = categories[key]
        category["items"].append({"id": identifier, "title": title, "entry_url": url})
        category["count"] += 1
        category["estimated_minutes"] += task["minutes"]
    return {"date": plan["day"], "generated_at": plan["generated_at"], **categories,
            "total": sum(group["count"] for group in categories.values()),
            "estimated_minutes": sum(group["estimated_minutes"] for group in categories.values()),
            "completed": not pending and plan["completed_minutes"] > 0}


def cram_today(db, limit):
    user_id = current_user_id()
    plan = plan_policy.build_daily_plan(db, user_id=user_id, mode="cram")
    groups = point_groups(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id).order_by(KnowledgePoint.id)).all())
    serialized = points_out(db, [merged_view(group) for group in groups])
    by_point = {point.id: output for group, output in zip(groups, serialized) for point in group}
    pending = _pending(plan)
    words = _owned_by_id(db, UserWord, {task["action"]["ref_id"] for task in pending
                                       if task["kind"] == "word"})
    items, seen = [], set()
    for task in pending:
        if task["kind"] == "word":
            word = words.get(task["action"]["ref_id"])
            if word is None or ("word", word.id) in seen:
                continue
            seen.add(("word", word.id))
            priority = 0.6 * (100 - word.mastery) + 0.4 * min(word.wrong_count, 5) / 5 * 100
            items.append({"type": "word", "word": user_out(word), "mastery": word.mastery,
                          "priority": round(priority, 1), "reason": task["reason"]})
        elif task["kind"] != "watch" and task.get("target_point") in by_point:
            point = by_point[task["target_point"]]
            if ("point", point.id) in seen:
                continue
            seen.add(("point", point.id))
            mastery = progress_percent(point)
            priority = (0.4 * (100 - mastery) + 0.3 * (point.importance / 5 * 100)
                        + 0.3 * min(point.wrong_count, 5) / 5 * 100)
            items.append({"knowledge_point": point, "mastery": mastery, "wrong_count": point.wrong_count,
                          "importance": point.importance, "priority": round(priority, 1),
                          "reason": task["reason"]})
    # Keep plan ordering (due first); limit only truncates this compatibility view.
    return CramOut(generated_at=datetime.fromisoformat(plan["generated_at"].replace("Z", "+00:00"))
                   .astimezone(timezone.utc), items=items[:limit],
                   summary={"total": len(groups),
                            "weak": sum(any(is_weak(point) for point in group) for group in groups),
                            "critical": sum(any(level_index(point) < 2 for point in group) for group in groups)})
