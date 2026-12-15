"""Database-backed approvals. Legacy handler commits release only inner savepoints."""
import json
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ...models import (AiNote, ChatCardDraft, ChatDrill, Course, CourseLesson, CourseSpecDraft,
                       Chunk, Document, LearningEvent, WordGoal, ChatMessage)
from ...models.memory_models import LearnerMemory
from ..materials import documents
from ..teaching import course_spec_drafts
from . import action_store as store, agent_actions
from .action_confirm import digest
from .action_verify import version
from .ai_contract import ToolError


def _owned(db, model, user, key):
    row = db.scalar(select(model).where(model.user_id == user, model.id == key)
                    .execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, "Target unavailable")
    return row


def _lessons(db, user, course):
    return list(db.scalars(select(CourseLesson).where(
        CourseLesson.user_id == user, CourseLesson.course_id == course
    ).order_by(CourseLesson.order_index, CourseLesson.id)))


def snapshot(db, user, name, args):
    rows = []
    if name in ("update_course_outline", "upsert_lesson_content"):
        course = _owned(db, Course, user, args["course_id"])
        rows = [course, *_lessons(db, user, course.id)]
        ids = {item.id for item in rows[1:]}
        required = [args.get("lesson_id"), *(item.get("lesson_id") for item in args.get("lessons", []))]
        if any(key and key not in ids for key in required):
            raise HTTPException(404, "Lesson unavailable")
    elif name == "grade_and_record":
        rows = [_owned(db, ChatDrill, user, args["drill_id"])]
    elif name == "remember_learner_memory":
        rows = db.scalars(select(LearnerMemory).where(
            LearnerMemory.user_id == user, LearnerMemory.tier == args.get("tier", "core"),
            True if args.get("tier", "core") == "core" else LearnerMemory.title == args["title"]).order_by(LearnerMemory.id))
    elif name == "create_english_study_plan":
        rows = db.scalars(select(WordGoal).where(
            WordGoal.user_id == user, WordGoal.status == "active").order_by(WordGoal.id))
    elif name == "save_note_or_card_draft" and args.get("lesson_id"):
        lesson = _owned(db, CourseLesson, user, args["lesson_id"])
        rows = db.scalars(select(AiNote).where(
            AiNote.user_id == user, AiNote.chapter_key == f"lesson:{lesson.id}",
            AiNote.status == "draft").order_by(AiNote.id))
    # Persist fingerprints only. Drill solutions and prior course content stay private.
    hashes = [version(json.dumps([getattr(row, col.key) for col in row.__mapper__.column_attrs],
                                 default=str, sort_keys=True)) for row in rows]
    return json.dumps(hashes) if hashes else None


def prepare(db, user, name, raw, policy, scope):
    from .ai_tools import TOOLS
    try:
        args = TOOLS[name].args_model.model_validate(raw).model_dump(mode="json", exclude_unset=True)
    except ValidationError as exc:
        raise HTTPException(422, "Invalid action arguments") from exc
    bound = {"changes": args}
    if name == "create_study_course" and scope:
        if scope.subject_id:
            if args.get("subject_id") not in (None, scope.subject_id):
                raise HTTPException(403, "Subject outside scope")
            args["subject_id"] = scope.subject_id
        if scope.document_ids is not None:
            bound["allowed_ids"] = list(scope.document_ids)
            if set(args.get("document_ids", [])) - set(scope.document_ids):
                raise HTTPException(403, "Document outside scope")
    before = snapshot(db, user, name, args)
    target = next((args[k] for k in ("lesson_id", "course_id", "drill_id", "title", "book")
                   if args.get(k)), "")
    preview = dict(target_label=f"{policy.resource} {target}".strip(), changes=args,
                   reversible=False, expected_version=version(before), result_hash=digest([name, bound]))
    if name == "update_course_outline":
        preview["replaces_entire_outline"] = True
        preview["current_lessons"] = [{"lesson_id": row.id, "title": row.title}
                                      for row in _lessons(db, user, args["course_id"])]
    return bound, before, preview


def verify(db, user, name, args, data):
    def read(model, key):
        return _owned(db, model, user, key)

    if name == "save_note_or_card_draft":
        key = data["draft_id"]
        if args.kind == "card":
            card = read(ChatCardDraft, key)
            return (card.title, card.front, card.back) == (args.title, args.content, args.back or "")
        event = db.get(LearningEvent, key)
        if event and event.user_id == user:
            return event.detail.get("text") == args.content and event.detail.get("title") == args.title
        note = read(AiNote, key)
        return note.title == args.title and note.content_json.get("markdown") == args.content
    if name == "remember_learner_memory":
        memory = read(LearnerMemory, data["memory_id"])
        return (memory.title, memory.summary, memory.status) == (args.title, args.summary, "active")
    if name == "save_text_to_library":
        doc = read(Document, data["document_id"])
        from .ai_tool_docs import active_chunk
        count = db.scalar(select(func.count()).select_from(Chunk).where(
            Chunk.user_id == user, Chunk.document_id == doc.id, active_chunk()))
        return (doc.title == args.title.strip() and count == data["chunk_count"] and count > 0
                and (documents.STORAGE_ROOT / doc.file_path).read_bytes() == args.content.strip().encode())
    if name == "create_study_course":
        draft = read(CourseSpecDraft, data["draft_id"])
        return (draft.title, draft.goal) == (args.title.strip(), args.goal.strip())
    if name == "create_english_study_plan":
        goal = read(WordGoal, data["plan_id"])
        return goal.status == "active" and all(getattr(goal, k) == v for k, v in args.model_dump(exclude_none=True).items())
    if name == "pull_mistake_drill":
        return all(read(ChatDrill, item["drill_id"]).question_id == item["question_id"] for item in data["items"])
    if name == "grade_and_record":
        return read(ChatDrill, args.drill_id).result_json == data
    if name == "upsert_lesson_content":
        lesson = read(CourseLesson, args.lesson_id)
        return lesson.course_id == args.course_id and lesson.content_md == args.content_md and (
            args.title is None or lesson.title == args.title) and (
            args.objectives is None or lesson.objectives == args.objectives)
    if name == "update_course_outline":
        rows = _lessons(db, user, args.course_id)
        return len(rows) == len(args.lessons) and all(
            row.order_index == i and row.title == item.title and (not item.lesson_id or row.id == item.lesson_id)
            and (item.objectives is None or row.objectives == item.objectives)
            for i, (row, item) in enumerate(zip(rows, args.lessons), 1))
    return False


def _dispatch(db, run, name, tool, args, bound):
    if name == "create_study_course":
        from .ai_tool_course import _draft_result
        from ...schemas.course_spec import CourseSpecInput
        identifier = course_spec_drafts.prepare(
            db, session_id=run.session_id, turn_key=None, title=args.title.strip(), goal=args.goal.strip(),
            subject_id=args.subject_id, document_ids=args.document_ids, allowed_ids=bound.get("allowed_ids"),
            preferences=args.course_spec or CourseSpecInput())
        return _draft_result(identifier).data
    kwargs = {"message_id": run.message_id} if name == "save_note_or_card_draft" else {}
    return tool(db, run.user_id, args, **kwargs).data


def execute(db, run, step, confirmation):
    from .ai_tools import TOOLS, _ACTION_HANDLERS
    user, name, bound = run.user_id, step.tool_name, confirmation.args_json
    changes = bound["changes"]
    if digest([name, bound]) != step.result_hash or snapshot(db, user, name, changes) != step.snapshot:
        raise HTTPException(409, "Version conflict")
    tool = TOOLS[name]
    args = tool.args_model.model_validate(changes)
    db.flush()
    file = None
    try:
        with Session(bind=db.connection(), join_transaction_mode="create_savepoint",
                     info={"agent_action": True}) as inner:
            data = _dispatch(inner, run, name, _ACTION_HANDLERS[name], args, bound)
            inner.commit()
        db.expire_all()
        if name == "save_text_to_library":
            path = _owned(db, Document, user, data["document_id"]).file_path
            if not path:
                raise HTTPException(409, "Missing document file")
            file = documents.STORAGE_ROOT / path
        if not verify(db, user, name, args, data):
            raise HTTPException(409, "Verification failed")
        if run.message_id and name in ("pull_mistake_drill", "create_study_course"):
            message = _owned(db, ChatMessage, user, run.message_id)
            agent_actions.bind_message_artifacts(db, user, message, data.get("items", []),
                                                 [data["item"]] if "item" in data else [])
        run.status = step.status = "completed"
        receipt = dict(verified=True, verifier="database", target_label=step.entity_ref,
                       result_hash=step.result_hash, result=data)
        events = [store.emit(db, run, step, "artifact_changed", target_label=step.entity_ref),
                  store.emit(db, run, step, "verification_result", **receipt)]
        db.commit()
    except ToolError as exc:
        raise HTTPException(422, exc.message) from exc
    except Exception:
        if file:
            file.unlink(missing_ok=True)
        raise
    return dict(status="completed", events=events, verification=receipt)


def sync_mirror(db, user, name, changes):
    from .ai_tools import TOOLS
    args = TOOLS[name].args_model.model_validate(changes)
    if name == "save_note_or_card_draft" and args.kind == "note":
        agent_actions._sync_workspace(args.title, args.content, user_id=user)
    if name == "remember_learner_memory":
        agent_actions.sync_memory_markdown(db, user)
