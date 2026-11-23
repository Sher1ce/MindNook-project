"""S2-C 对话内受控动作：拉取错题重测、确定性判分记账、草稿沉淀与白名单工作台建议。"""
from __future__ import annotations

import hashlib
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    AiNote, ChatCardDraft, ChatDrill, ChatMessage, Course, CourseLesson,
    KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, MistakeState, Question,
    ReviewItem, now,
)
from ..schemas.agent_actions import (
    STATIC_ROUTES, DraftArgs, DraftOut, DrillGrade, GradeDrillArgs,
    InChatDrill, PullDrillArgs, WorkspaceAction, WorkspaceArgs,
)
from ..wisdom_models import WisdomNode
from . import exam_guard, exam_mode
from .ai_contract import CODE_FORBIDDEN, CODE_INVALID_ARGS, ToolError, ToolOutput
from .wisdom_observations import emit_domain_signal

_DRILL_TTL_MINUTES = 120
_SPACE = re.compile(r"\s+")
_WORKSPACE_LABELS = {
    "courses": "课程学习",
    "lesson": "当前课时",
    "practice": "巩固自测",
    "memories": "智慧库",
    "heatmap": "掌握热力图",
    "notes": "学习档案",
    "library": "资料库",
    "english": "英语学习",
    "ocr": "识图",
    "papers": "论文分析",
    "paper-compare": "多篇对比",
    "packs": "知识包",
}


def _check_not_exam(db: Session) -> None:
    exam_guard.guard_output(db)
    active = exam_mode.active_for(db)
    if active is not None:
        raise ToolError(CODE_FORBIDDEN, "考试进行中，暂不支持该动作")


def _fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm_answer(text: str) -> str:
    return _SPACE.sub("", (text or "").strip()).casefold()


def _is_correct(question: Question, submitted: str) -> bool:
    expected = _norm_answer(question.answer or "")
    actual = _norm_answer(submitted)
    if not expected or not actual:
        return False
    if expected == actual:
        return True
    if question.type in {"single_choice", "choice"} and len(expected) == 1 and actual.startswith(expected):
        return len(actual) == 1 or actual[1] in {".", "、", ")", "）"}
    return False


def _normalize_options(raw_options: list | None) -> list[dict]:
    normalized = []
    for idx, item in enumerate(raw_options or []):
        if isinstance(item, dict) and "key" in item and "text" in item:
            normalized.append({"key": str(item["key"]), "text": str(item["text"])})
        elif isinstance(item, str):
            text = item.strip()
            key = text[0].upper() if len(text) >= 2 and text[0].isalpha() and text[1] in {".", "、", ")", "）"} else chr(65 + idx)
            body = text[2:].strip() if len(text) >= 2 and text[0].isalpha() and text[1] in {".", "、", ")", "）"} else text
            normalized.append({"key": key, "text": body})
    return normalized


def _drill_payload(drill: ChatDrill, question: Question) -> dict:
    return InChatDrill(
        drill_id=drill.id,
        question_id=question.id,
        stem=question.stem,
        options=_normalize_options(question.options),
        expires_at=drill.expires_at,
    ).model_dump(mode="json")


def pull_mistake_drill(db: Session, user_id: str, args: PullDrillArgs) -> ToolOutput:
    """从待复测错题/复习队列拉取隔离答案的对话内重测题。"""
    _check_not_exam(db)
    point_qids = None
    if args.knowledge_point_id:
        point_qids = select(KnowledgePointQuestion.question_id).where(
            KnowledgePointQuestion.knowledge_point_id == args.knowledge_point_id,
        )

    stmt = (
        select(Question)
        .outerjoin(MistakeState, (MistakeState.question_id == Question.id) & (MistakeState.user_id == user_id))
        .outerjoin(ReviewItem, (ReviewItem.question_id == Question.id) & (ReviewItem.user_id == user_id))
        .where(Question.user_id == user_id)
    )
    if point_qids is not None:
        stmt = stmt.where(Question.id.in_(point_qids))
    if args.subject_id:
        subj_qids = (
            select(KnowledgePointQuestion.question_id)
            .join(KnowledgePoint, KnowledgePoint.id == KnowledgePointQuestion.knowledge_point_id)
            .where(KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == args.subject_id)
        )
        stmt = stmt.where(Question.id.in_(subj_qids))

    stmt = stmt.order_by(
        MistakeState.status == "pending",
        ReviewItem.due_at.asc().nullslast(),
        Question.id,
    ).limit(args.limit)
    questions = list(db.scalars(stmt))
    if not questions:
        return ToolOutput({"items": []}, empty=True)

    expires = now() + timedelta(minutes=_DRILL_TTL_MINUTES)
    items = []
    for q in questions:
        drill = ChatDrill(
            user_id=user_id,
            message_id=None,
            question_id=q.id,
            expires_at=expires,
            question_fingerprint=_fingerprint(f"{q.id}:{q.stem}:{q.answer}"),
        )
        db.add(drill)
        db.flush()
        items.append(_drill_payload(drill, q))
    db.commit()
    return ToolOutput({"items": items})


def submit_drill_grade(db: Session, user_id: str, drill_id: str, args: GradeDrillArgs | dict) -> DrillGrade:
    """确定性判分并原子幂等写入 knowledge_evidence，同时刷新错题复测状态。"""
    exam_guard.guard_output(db)
    if exam_mode.active_for(db) is not None:
        raise HTTPException(409, {"code": "EXAM_ACTIVE"})

    drill = db.scalar(select(ChatDrill).where(ChatDrill.id == drill_id, ChatDrill.user_id == user_id))
    if drill is None:
        raise HTTPException(404, "未找到该重测题")
    question = db.scalar(select(Question).where(Question.id == drill.question_id, Question.user_id == user_id))
    if question is None:
        raise HTTPException(404, "题目不存在")

    answer_text = args.answer if isinstance(args, GradeDrillArgs) else str(args.get("answer", ""))
    used_hint = bool(args.used_hint if isinstance(args, GradeDrillArgs) else args.get("used_hint", False))
    used_answer = bool(args.used_answer if isinstance(args, GradeDrillArgs) else args.get("used_answer", False))
    sub_fp = _fingerprint(f"{answer_text}|{int(used_hint)}|{int(used_answer)}")

    if drill.submission_fingerprint == sub_fp and drill.result_json:
        return DrillGrade.model_validate(drill.result_json)
    if drill.expires_at < now() and not drill.result_json:
        raise HTTPException(410, "重测题已过期，请重新拉取")

    correct = _is_correct(question, answer_text)
    independent = correct and not used_hint and not used_answer
    point_ids = list(db.scalars(
        select(KnowledgePointQuestion.knowledge_point_id).where(KnowledgePointQuestion.question_id == question.id),
    ))
    evidence_ids: list[str] = []
    for pid in point_ids:
        dedupe = f"chat_drill:{drill.id}:{pid}"
        existing = db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == user_id, KnowledgeEvidence.dedupe_key == dedupe,
        ))
        if existing is None:
            ev = KnowledgeEvidence(
                user_id=user_id,
                knowledge_point_id=pid,
                question_id=question.id,
                correct=correct,
                independent=independent,
                used_hint=used_hint,
                used_answer=used_answer,
                source="review",
                dedupe_key=dedupe,
                detail={"drill_id": drill.id, "origin": "chat_drill"},
            )
            db.add(ev)
            try:
                db.flush()
                existing = ev
            except IntegrityError:
                db.rollback()
                existing = db.scalar(select(KnowledgeEvidence).where(
                    KnowledgeEvidence.user_id == user_id, KnowledgeEvidence.dedupe_key == dedupe,
                ))
        if existing is not None:
            evidence_ids.append(existing.id)

    mistake = db.scalar(select(MistakeState).where(
        MistakeState.user_id == user_id, MistakeState.question_id == question.id,
    ))
    redo_verified = False
    if mistake is not None:
        if independent:
            mistake.status = "redo_passed"
            mistake.corrected_at = now()
            mistake.redone_at = now()
            mistake.redo_evidence_id = evidence_ids[0] if evidence_ids else None
            redo_verified = True
        else:
            mistake.status = "pending"
            mistake.redo_at = now()

    grade = DrillGrade(
        drill_id=drill.id,
        question_id=question.id,
        correct=correct,
        score=1.0 if correct else 0.0,
        independent=independent,
        evidence_ids=evidence_ids,
        redo_verified=redo_verified,
    )
    drill.submission_fingerprint = sub_fp
    drill.result_json = grade.model_dump(mode="json")
    emit_domain_signal(
        db,
        user_id,
        origin_kind="chat_drill",
        origin_key=f"drill:{drill.id}",
        focus_key=point_ids[0] if point_ids else f"q:{question.id}",
        point_ids=point_ids,
        correct=correct,
        evidence_id=evidence_ids[0] if evidence_ids else None,
        urgent_title=f"对话重测卡点：{question.stem[:40]}",
        urgent_summary=f"question:{question.id}; independent={independent}",
    )
    db.commit()
    return grade


def grade_and_record(db: Session, user_id: str, args: GradeDrillArgs) -> ToolOutput:
    """工具包装：在对话内调用确定性判分并记录证据。"""
    try:
        grade = submit_drill_grade(db, user_id, args.drill_id, args)
    except HTTPException as exc:
        raise ToolError(CODE_FORBIDDEN if exc.status_code in {403, 409} else CODE_INVALID_ARGS, str(exc.detail))
    return ToolOutput(grade.model_dump(mode="json"))


def save_note_or_card_draft(db: Session, user_id: str, args: DraftArgs, *, message_id: str | None = None) -> ToolOutput:
    """仅保存草稿（Note status='draft' 或 ChatCardDraft），绝不覆盖定稿或修改掌握度。"""
    _check_not_exam(db)
    if args.kind == "note":
        subject_id = None
        course_id = None
        if args.lesson_id:
            lesson = db.scalar(select(CourseLesson).where(CourseLesson.id == args.lesson_id, CourseLesson.user_id == user_id))
            if lesson is None:
                raise ToolError(CODE_FORBIDDEN, "未找到指定讲次")
            course = db.scalar(select(Course).where(Course.id == lesson.course_id, Course.user_id == user_id))
            course_id = course.id if course else None
            subject_id = course.subject_id if course else None
        note = AiNote(
            user_id=user_id,
            subject_id=subject_id,
            course_id=course_id,
            lesson_id=args.lesson_id,
            chapter_key=f"lesson:{args.lesson_id}" if args.lesson_id else "chat:draft",
            title=args.title,
            content_json={"markdown": args.content, "source": "chat_draft"},
            citations_json=[],
            scope_json={"point_ids": args.point_ids or []},
            status="draft",
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        return ToolOutput(DraftOut(draft_id=note.id, kind="note").model_dump(mode="json"))

    draft = ChatCardDraft(
        user_id=user_id,
        message_id=message_id,
        title=args.title,
        front=args.content,
        back=args.back or "",
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return ToolOutput(DraftOut(draft_id=draft.id, kind="card").model_dump(mode="json"))


def suggest_workspace_actions(db: Session, user_id: str, args: WorkspaceArgs) -> ToolOutput:
    """校验白名单路由并生成精确的会话上方工作台推荐动作。"""
    _check_not_exam(db)
    route = f"/{args.kind}"
    label = _WORKSPACE_LABELS.get(args.kind, "工作台")
    if args.kind == "lesson" and args.target_id:
        lesson = db.scalar(select(CourseLesson).where(CourseLesson.id == args.target_id, CourseLesson.user_id == user_id))
        if lesson is None:
            raise ToolError(CODE_FORBIDDEN, "未找到指定讲次")
        route = f"/courses/{lesson.course_id}/lessons/{lesson.id}"
        label = f"前往课时《{lesson.title[:28]}》"
    elif args.kind == "practice":
        tab = args.tab or "review"
        route = f"/practice?tab={tab}"
        tab_names = {"today": "今日任务", "review": "错题重测", "quiz": "刷题自测", "cram": "考试救急", "good-questions": "好题库"}
        label = f"前往「巩固自测 · {tab_names.get(tab, '错题重测')}」"
    elif args.kind == "memories" and args.target_id:
        node = db.scalar(select(WisdomNode).where(WisdomNode.id == args.target_id, WisdomNode.user_id == user_id))
        if node is None:
            raise ToolError(CODE_FORBIDDEN, "未找到指定智慧库节点")
        route = "/memories"
        label = f"在智慧库查看「{node.title[:24]}」"
    elif route not in STATIC_ROUTES:
        route = "/courses"

    action = WorkspaceAction(
        kind=args.kind,
        target_id=args.target_id,
        route=route,
        label=label,
        reason_code=args.reason_code,
    )
    return ToolOutput({"item": action.model_dump(mode="json")})


def bind_message_artifacts(db: Session, user_id: str, message: ChatMessage, drills: list[dict], actions: list[dict]) -> None:
    """将本轮产出的重测题与建议动作绑定并持久化到 assistant 消息。"""
    if drills:
        drill_ids = [item.get("drill_id") for item in drills if item.get("drill_id")]
        for drill in db.scalars(select(ChatDrill).where(ChatDrill.id.in_(drill_ids), ChatDrill.user_id == user_id)):
            drill.message_id = message.id
        message.agent_drills_json = drills[:3]
    if actions:
        message.agent_actions_json = {"message_id": message.id, "items": actions[:3]}


TOOL_DEFINITIONS = (
    ("pull_mistake_drill", "从错题/待复测库拉取隔离答案的对话内重测题", PullDrillArgs, pull_mistake_drill),
    ("grade_and_record", "对用户在对话内提交的重测答案进行确定性判分并写入学习证据", GradeDrillArgs, grade_and_record),
    ("save_note_or_card_draft", "将对话中总结的内容保存为学习档案草稿或复习卡草稿", DraftArgs, save_note_or_card_draft),
    ("suggest_workspace_actions", "当讲完核心题型/考点、发现薄弱点或需要系统精讲与集中刷题时，主动推荐对应课时（kind='lesson'）或巩固自测（kind='practice'）直达卡片", WorkspaceArgs, suggest_workspace_actions),
)
