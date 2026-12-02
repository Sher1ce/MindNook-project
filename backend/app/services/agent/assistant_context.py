"""shared：Q9 五入口白名单、归属/作答隔离、UTF-8 总预算。只读取业务表。"""
import json
from contextvars import ContextVar
from datetime import timedelta
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import exists, func, select
from sqlalchemy.exc import SQLAlchemyError

from ..platform.auth_context import current_user_id
from ...models.curation_models import active_chunk
from ...models import (
    AiNote, Chunk, Course, CourseLesson, Document, KnowledgePoint,
    KnowledgePointDocument, KnowledgePointQuestion, LessonPoint, MistakeState,
    Question, Quiz, QuizAttempt, ReviewHistory, ReviewItem, Subject, TeachingSession,
    now,
)
from ...schemas.assistant import Anchors
from . import ai_tools
from ..teaching import daily_plan
from ..knowledge import mastery_overview
from .ai_contract import CODE_BUDGET_EXCEEDED, ToolBudget, ToolError, encode_size, iso_utc, safe_error_code
from ..knowledge.notes_context import owned, read_sources, scope_for_note

MAX_CONTEXT_BYTES = 8 * 1024
MAX_CONTEXT_PATH_STEPS = 5
REQUEST_TOOL_BUDGET = ContextVar("assistant_tool_budget", default=None)
SURFACE_ANCHORS = {
    "home": set(),
    "course": {"subject_id", "course_id", "lesson_id", "point_id", "doc_id"},
    "document": {"subject_id", "doc_id"},
    "notes": {"subject_id", "course_id", "lesson_id", "point_id", "note_id"},
    "review": {"subject_id", "point_id", "review_item_id"},
}
ACTIVE_WINDOW = timedelta(hours=2)   # 仅近期作答活动才拦课程/复习入口
STALE_HOURS = 24                     # 超 24h 未更新且未结束 → 视为 abandoned 并关闭
BLOCKING_SURFACES = frozenset({"course", "review"})

MODELS = {"subject_id": Subject, "course_id": Course, "lesson_id": CourseLesson,
          "point_id": KnowledgePoint, "doc_id": Document, "note_id": AiNote,
          "review_item_id": ReviewItem}


def close_stale_in_session(db, *, user_id=None, hours=STALE_HOURS,
                           dry_run=False) -> dict:
    """幂等关闭超时未更新的教学会话：status→done（既有 CHECK 无 abandoned 值），
    并在 rubric 记录 abandoned 标记；返回扫描/关闭清单。dry_run 不写库。"""
    cutoff = now() - timedelta(hours=hours)
    query = select(TeachingSession).where(
        TeachingSession.status != "done", TeachingSession.updated_at < cutoff)
    if user_id is not None:
        query = query.where(TeachingSession.user_id == user_id)
    sessions = list(db.scalars(query.order_by(TeachingSession.updated_at)))
    identifiers = [session.id for session in sessions]
    if sessions and not dry_run:
        stamp = iso_utc(now())
        for session in sessions:
            session.status = "done"
            session.rubric = {**(session.rubric or {}), "abandoned": True,
                              "abandoned_at": stamp,
                              "abandoned_reason": f"stale_{hours}h"}
        db.commit()
    return {"dry_run": dry_run, "hours": hours, "scanned": len(sessions),
            "closed": 0 if dry_run else len(sessions), "sessions": identifiers}


def close_stale_sessions(target_engine, *, hours=STALE_HOURS, dry_run=True,
                         user_id=None) -> dict:
    """离线清理入口（scripts/close_stale_sessions.py 默认 dry-run）。"""
    from sqlalchemy.orm import sessionmaker
    factory = sessionmaker(bind=target_engine, expire_on_commit=False)
    with factory() as session:
        return close_stale_in_session(session, user_id=user_id, hours=hours,
                                      dry_run=dry_run)


def guard_assessment(db, user_id, surface=None):
    """按入口作答守卫：home/notes/document 不拦；course/review 仅拦近 2h 活动。

    先惰性关闭 24h+ 未更新的会话（abandoned），避免历史 running 会话永久 409；
    surface=None 视为旧调用方（保守拦截），新入口必须显式传 surface。
    """
    close_stale_in_session(db, user_id=user_id)
    if surface is not None and surface not in BLOCKING_SURFACES:
        return
    recent = now() - ACTIVE_WINDOW
    active = db.scalar(select(TeachingSession.id).where(
        TeachingSession.user_id == user_id, TeachingSession.status != "done",
        TeachingSession.updated_at >= recent).limit(1))
    pending = db.scalar(select(Quiz.id).where(
        Quiz.user_id == user_id, Quiz.created_at >= recent,
        ~exists(select(QuizAttempt.id).where(QuizAttempt.quiz_id == Quiz.id,
                                             QuizAttempt.user_id == user_id))).limit(1))
    if active or pending:
        raise HTTPException(409, "有近期未结束的作答，请先完成作答或使用现有题目提示入口")


def resolve(db, user_id, surface, anchors):
    if surface not in SURFACE_ANCHORS:
        raise HTTPException(422, "未知助手入口")
    anchors = anchors if isinstance(anchors, Anchors) else Anchors.model_validate(anchors)
    values = anchors.model_dump(exclude_none=True)
    # 校验所有显式引用，即使入口不支持，也不能绕过归属检查。
    rows = {key: owned(db, MODELS[key], value, user_id) for key, value in values.items()}
    if values.keys() - SURFACE_ANCHORS[surface]:
        raise HTTPException(422, "引用与助手入口不匹配")
    required = {"course": {"course_id", "lesson_id", "point_id"}, "document": {"doc_id"},
                "notes": {"note_id"}, "review": {"review_item_id"}}
    if surface != "home" and not values.keys() & required[surface]:
        raise HTTPException(422, "请选择当前入口的学习对象")
    note = rows.get("note_id")
    item = rows.get("review_item_id")
    if item:
        rows["question"] = owned(db, Question, item.question_id, user_id)
        source_doc = rows["question"].source_document_id
        if source_doc:
            rows["review_document"] = owned(db, Document, source_doc, user_id)
        linked = set(db.scalars(select(KnowledgePointQuestion.knowledge_point_id).where(
            KnowledgePointQuestion.question_id == item.question_id)))
        if "point_id" in rows and rows["point_id"].id not in linked:
            raise HTTPException(404, "复习与知识点不匹配")
        point_subjects = set(db.scalars(select(KnowledgePoint.subject_id).where(
            KnowledgePoint.id.in_(linked), KnowledgePoint.user_id == user_id))) - {None}
        if "subject_id" in rows and point_subjects and rows["subject_id"].id not in point_subjects:
            raise HTTPException(404, "复习与学科不匹配")
    if note:
        for key in ("course_id", "lesson_id"):
            identifier = getattr(note, key)
            if key in rows and rows[key].id != identifier:
                raise HTTPException(404, "笔记范围不匹配")
            if identifier:
                rows[key] = owned(db, MODELS[key], identifier, user_id)
        if "point_id" in rows and rows["point_id"].id not in note.scope_json.get("point_ids", []):
            raise HTTPException(404, "笔记范围不匹配")
    lesson = rows.get("lesson_id")
    if lesson:
        if "course_id" in rows and rows["course_id"].id != lesson.course_id:
            raise HTTPException(404, "课程与讲次不匹配")
        rows["course_id"] = owned(db, Course, lesson.course_id, user_id)
    course = rows.get("course_id")
    point = rows.get("point_id")
    doc = rows.get("doc_id")
    if course and point:
        statement = select(LessonPoint.id).join(CourseLesson).where(
            LessonPoint.point_id == point.id, CourseLesson.course_id == course.id,
            CourseLesson.user_id == user_id)
        if lesson:
            statement = statement.where(LessonPoint.lesson_id == lesson.id)
        if db.scalar(statement.limit(1)) is None:
            raise HTTPException(404, "知识点不属于当前课程或讲次")
    if course and doc and doc.id not in (course.source_document_ids or []):
        raise HTTPException(404, "资料不属于当前课程")
    if point and doc and db.scalar(select(KnowledgePointDocument.id).where(
        KnowledgePointDocument.knowledge_point_id == point.id,
        KnowledgePointDocument.document_id == doc.id)) is None:
        raise HTTPException(404, "资料不属于当前知识点")
    subjects = {row.subject_id for row in rows.values() if hasattr(row, "subject_id")
                and row.subject_id is not None}
    if "subject_id" in rows:
        subjects.add(rows["subject_id"].id)
    if len(subjects) > 1:
        raise HTTPException(404, "学习对象跨学科")
    if subjects:
        rows["subject_id"] = owned(db, Subject, next(iter(subjects)), user_id)
    return rows


class Builder:
    def __init__(self, db, user_id, surface):
        self.db, self.user_id = db, user_id
        self.context = {"surface": surface, "facts": {}, "context_meta": {
            "bytes": 0, "truncated": False, "sources": [], "used_tools": [],
            "tool_calls": 0, "budget_exceeded": False, "unavailable": False}}
        self.budget = REQUEST_TOOL_BUDGET.get() or ToolBudget(session_id="assistant")
        self.units = []

    def tool(self, name, args):
        try:
            self.budget.consume()
            self.context["context_meta"]["tool_calls"] = self.budget.uses
            self.context["context_meta"]["used_tools"].append(name)
            tool = ai_tools.TOOLS[name]
            return tool.handler(self.db, self.user_id, tool.args_model.model_validate(args)).data
        except ToolError as exc:
            self.context["context_meta"]["budget_exceeded"] = exc.code == CODE_BUDGET_EXCEEDED
            self.context["context_meta"]["unavailable"] = True
            return {}
        except SQLAlchemyError:
            self.context["context_meta"]["unavailable"] = True
            return {}

    def add(self, key, value, kind, identifier, *, locator="", version="1",
            document_id=None):
        source = {"source": f"{kind}:{identifier}", "kind": kind,
                  "id": identifier, "version": str(version), "locator": locator}
        if document_id:
            source["document_id"] = document_id
        self.units.append((key, value, source))

    def finish(self):
        """单位按优先级入队，超限丢尾；数据与引用原子保留，永不留下悬空引用。"""
        ctx = self.context
        meta = ctx["context_meta"]
        seen = set()
        for key, value, source in self.units:
            previous = json.loads(json.dumps(ctx, ensure_ascii=False))
            ctx["facts"].setdefault(key, []).append(value)
            if source["source"] not in seen:
                meta["sources"].append(source)
            meta["bytes"] = MAX_CONTEXT_BYTES  # 字节数字位数保守预留
            if encode_size(ctx) > MAX_CONTEXT_BYTES:
                ctx = previous
                meta = ctx["context_meta"]
                meta["truncated"] = True
                break
            seen.add(source["source"])
        for _ in range(4):
            meta["bytes"] = encode_size(ctx)
        return ctx


def _mistakes(builder, point_ids, subject_id=None):
    if not point_ids:
        return
    stmt = select(MistakeState).where(MistakeState.user_id == builder.user_id)
    if subject_id:
        stmt = stmt.where(MistakeState.subject_id == subject_id)
    for item in builder.db.scalars(stmt.order_by(MistakeState.updated_at.desc()).limit(100)):
        ids = sorted(set(item.point_ids or []) & set(point_ids))
        if ids:
            builder.add("mistakes", {"id": item.id, "point_ids": ids,
                "safe_error_code": safe_error_code(item.cause)}, "mistake", item.id,
                version=item.version)
            if sum(key == "mistakes" for key, *_ in builder.units) >= 3:
                break


def _home(builder):
    db, uid = builder.db, builder.user_id
    # 当前唯一计划服务已核对为只读 GET 投影；不调用任何生成/完成接口。
    if uid == current_user_id(allow_default=True):
        plan = daily_plan.build_daily_plan(db, user_id=uid)
        builder.add("today", {"day": plan["day"], "total_minutes": plan["total_minutes"],
            "completed_minutes": plan["completed_minutes"], "items": [{
                "id": t["id"], "kind": t["kind"], "title": str(t.get("target_point_name") or t["kind"])[:100],
                "estimated_minutes": t["minutes"], "state": t["status"],
                "reason": str(t.get("reason") or "")[:160]}
                for t in plan["tasks"][:5]]}, "task", "today:" + plan["day"])
    due = builder.tool("get_review_due", {"limit": 5})
    builder.add("review_due", due, "task", "review_due")
    overview = mastery_overview.mastery_overview(db, uid)
    for group in overview["subjects"][:5]:
        builder.add("progress", {k: group[k] for k in ("subject_id", "counts", "total", "mastered")},
                    "task", "progress:" + str(group["subject_id"]))
    weak = mastery_overview.weak_by_subject(db, uid)
    items = [p for group in weak["groups"] for p in group["items"] if p["wrong_count"] > 0]
    items.sort(key=lambda p: (-p["wrong_count"], p["point_id"]))
    for point in items[:5]:
        builder.add("weak_points", {k: point[k] for k in ("point_id", "name", "stage", "wrong_count")},
                    "task", "weak_point:" + point["point_id"])
    paths = builder.tool("get_learning_path", {"limit": 3})
    if paths.get("recommendations"):
        builder.add("learning_paths", paths, "task", "learning_paths")


def _add_learning_path(builder, point_id):
    path = builder.tool("get_learning_path", {"point_id": point_id, "max_depth": 6})
    steps = path.get("steps")
    if steps:
        builder.add("learning_path", {
            "target": path["target"],
            "steps": steps[:MAX_CONTEXT_PATH_STEPS],
            "truncated": path["truncated"] or len(steps) > MAX_CONTEXT_PATH_STEPS,
        }, "task", "learning_path:" + point_id)


def _course(builder, rows):
    course, lesson, point = (rows.get(key) for key in ("course_id", "lesson_id", "point_id"))
    if point:
        mastery = builder.tool("get_mastery", {"point_id": point.id})
        builder.add("point", {"id": point.id, "name": point.name[:100], **mastery},
                    "task", "mastery:" + point.id, version=point.version)
        _mistakes(builder, [point.id], point.subject_id)
    if course:
        builder.add("course", {"id": course.id, "title": course.title[:160],
            "goal": (course.goal or "")[:300]}, "task", course.id, version=course.stable_version)
    if lesson:
        builder.add("lesson", {"id": lesson.id, "title": lesson.title[:160],
            "order_index": lesson.order_index, "objectives": [x[:160] for x in lesson.objectives[:5] if isinstance(x, str)]},
            "task", lesson.id)
    if point:
        _add_learning_path(builder, point.id)
    doc_ids = set(course.source_document_ids or []) if course else set(builder.db.scalars(
        select(KnowledgePointDocument.document_id).where(KnowledgePointDocument.knowledge_point_id == point.id)))
    if point and course:
        doc_ids &= set(builder.db.scalars(select(KnowledgePointDocument.document_id).where(
            KnowledgePointDocument.knowledge_point_id == point.id)))
    if "doc_id" in rows:
        doc_ids &= {rows["doc_id"].id}
    subject = rows.get("subject_id")
    scope = SimpleNamespace(user_id=builder.user_id, subject_id=subject.id if subject else None,
                            document_ids=sorted(doc_ids))
    for src in read_sources(builder.db, scope)[:5]:
        builder.add("chunks", src, "chunk", src["source"].removeprefix("chunk:"),
                    locator=src["locator"], version=src["version"],
                    document_id=src.get("document_id"))


def quality(doc):
    stats = doc.clean_stats or {}
    count = stats.get("unknown_glyphs")
    return {"uncertain_glyph_count": count if type(count) is int else None,
            "issue_codes": (["parse_failed"] if doc.status == "failed" else []) +
            (["ocr_uncertain"] if type(count) is int and count > 20 else [])}


def _document(builder, doc):
    count = builder.db.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == doc.id, Chunk.user_id == builder.user_id, active_chunk()))
    builder.add("document", {"id": doc.id, "title": doc.title[:160], "subject_id": doc.subject_id,
        "status": doc.status, "source_type": doc.source_type, "version": iso_utc(doc.updated_at),
        "chunk_count": count, "quality": quality(doc)}, "document", doc.id,
        version=iso_utc(doc.updated_at), document_id=doc.id)


def _notes(builder, note):
    # 只投影公开章节字段，绝不遍历原始 JSON；不调用会写恢复状态的 get_note。
    content = note.content_json or {}
    public = {k: content[k] for k in ("summary", "points", "why_it_matters", "how_to_use", "pitfalls")
              if k in content and isinstance(content[k], (str, list))}
    # 列表逐项验证为文本，拒绝藏在 points 对象里的内部 JSON。
    public = {k: ([x[:400] for x in v[:5] if isinstance(x, str)] if isinstance(v, list) else v[:1200])
              for k, v in public.items()}
    builder.add("note", {"id": note.id, "title": note.title[:160], "status": note.status,
        "version": note.version, "public_sections": public}, "note", note.id, version=note.version)
    _mistakes(builder, note.scope_json.get("point_ids", []), note.subject_id)
    for src in read_sources(builder.db, scope_for_note(note))[:5]:
        builder.add("chapter_sources", src, "chunk", src["source"].removeprefix("chunk:"),
                    locator=src["locator"], version=src["version"],
                    document_id=src.get("document_id"))


def _review(builder, rows):
    item, question = rows["review_item_id"], rows["question"]
    builder.add("current", {"review_item_id": item.id, "question_id": question.id,
        "stem": question.stem[:800], "type": question.type,
        "options": [x[:160] for x in question.options[:8] if isinstance(x, str)]}, "mistake", item.id, version=item.version)
    history = builder.db.scalar(select(ReviewHistory).where(ReviewHistory.user_id == builder.user_id,
        ReviewHistory.review_item_id == item.id).order_by(ReviewHistory.created_at.desc()).limit(1))
    if history:
        builder.add("submission", {"id": history.id, "student_answer": history.answer[:600],
            "correct": history.correct}, "mistake", history.id)
    ids = list(builder.db.scalars(select(KnowledgePoint.id).join(KnowledgePointQuestion).where(
        KnowledgePointQuestion.question_id == question.id, KnowledgePoint.user_id == builder.user_id
    ).order_by(KnowledgePoint.id)))
    _mistakes(builder, ids)
    for point_id in ids[:3]:
        data = builder.tool("get_mastery", {"point_id": point_id})
        builder.add("mastery", data, "task", "mastery:" + point_id)
    if ids:
        point = rows.get("point_id")
        _add_learning_path(builder, point.id if point else ids[0])


def build_context(db, user_id, surface, anchors):
    rows = resolve(db, user_id, surface, anchors)
    guard_assessment(db, user_id, surface)
    builder = Builder(db, user_id, surface)
    if surface == "home":
        _home(builder)
    elif surface == "course":
        _course(builder, rows)
    elif surface == "document":
        _document(builder, rows["doc_id"])
    elif surface == "notes":
        _notes(builder, rows["note_id"])
    else:
        _review(builder, rows)
    return builder.finish()
