"""S2-C 对话内受控动作：拉取错题重测、确定性判分记账、草稿沉淀与白名单工作台建议。"""
from __future__ import annotations

import hashlib
import re
from datetime import date, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...models.memory_models import LearnerMemory
from ...models import (
    AiNote, ChatCardDraft, ChatDrill, ChatMessage, Course, CourseLesson,
    KnowledgePoint, KnowledgePointQuestion, MistakeState, Question,
    LearningEvent, ReviewItem, Subject, WordGoal, now,
)
from ...schemas.agent_actions import (
    STATIC_ROUTES, DraftArgs, DraftOut, DrillGrade, GradeDrillArgs,
    InChatDrill, PullDrillArgs, RememberMemoryArgs, WorkspaceAction, WorkspaceArgs,
)
from ...models.wisdom_models import WisdomNode
from ...schemas.ai_assistant import StrictArgs
from ..knowledge.evidence_policy import compute_independence
from ..knowledge.knowledge import points_for_question
from ..knowledge.knowledge_evidence import add_evidence, recompute_understanding, sanitize_evidence_detail
from ..review import word_plan
from ..review.mistake_states import record_chat_drill_outcome
from ..teaching import exam_guard, exam_mode
from .ai_contract import CODE_FORBIDDEN, CODE_INVALID_ARGS, ToolError, ToolOutput
from .chat_save import _sync_workspace
from ..knowledge.memory_lifecycle import add_or_reuse_memory
from ..wisdom.wisdom_memory_md import sync_memory_markdown
from ..wisdom.wisdom_observations import emit_domain_signal, record_observation

_DRILL_TTL_MINUTES = 120
_SPACE = re.compile(r"\s+")
_FOLLOWUP_OFFER = re.compile(
    r"(?:(?:要不要|需不需要|需要|想不想)(?:我)?(?:帮你|给你)?(?:把.{0,28}?)?"
    r"(?:整理成|做成|存成|存一份|写一份|生成|汇总成).{0,24}?"
    r"|(?:要不要|顺便|需不需要)[^。！？!?\n]{0,28}?(?:整理成|存成).{0,20}?)"
    r"(笔记|复习卡|知识卡片|卡片|清单|知识点)"
)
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
_PAGE_TITLES = {
    "/": "首页", "/english": "英语学习", "/courses": "课程学习", "/practice": "巩固自测",
    "/practice?tab=today": "今日任务", "/practice?tab=quiz": "刷题自测", "/practice?tab=cram": "考试救急",
    "/library": "资料库", "/papers": "论文分析", "/papers/compare": "论文对比", "/knowledge": "知识点",
    "/knowledge/heatmap": "掌握热力图", "/memories": "智慧库", "/notes/archive": "笔记与收藏",
    "/subjects": "学科", "/ocr": "识图", "/cards": "复习卡", "/settings": "设置",
}


class NavigateToPageArgs(StrictArgs):
    model_config = ConfigDict(str_strip_whitespace=False)
    url: str = Field(min_length=1, max_length=80)


class EnglishStudyPlanArgs(StrictArgs):
    book: Literal["CET4", "CET6"] | None = None
    target_per_week: int | None = Field(None, ge=1, le=5000, strict=True)
    start_date: date | None = None
    deadline: date | None = None


def navigate_to_page(_db: Session, _user_id: str, args: NavigateToPageArgs) -> ToolOutput:
    title = _PAGE_TITLES.get(args.url)
    if title is None and re.fullmatch(r"/courses/[A-Za-z0-9_-]{1,64}", args.url):
        title = "课程详情"
    if title is None:
        raise ToolError(CODE_INVALID_ARGS, "请选择允许的 MindNook 页面")
    return ToolOutput({"url": args.url, "title": title, "description": f"在 MindNook 中查看{title}", "cta": f"打开{title}"})


def create_english_study_plan(db: Session, user_id: str, args: EnglishStudyPlanArgs) -> ToolOutput:
    from contextlib import nullcontext
    with nullcontext() if db.info.get("agent_action") else word_plan.transaction(db):
        word_plan.lock_user(db, user_id)
        exam_mode.lock(db)
        _check_not_exam(db)
        active = db.scalar(select(WordGoal).where(WordGoal.user_id == user_id, WordGoal.status == "active")
                           .order_by(WordGoal.created_at.desc(), WordGoal.id).limit(1))
        settings = {"book": "CET4", "target_per_week": 100, "start_date": word_plan.today(), "deadline": None}
        if active is not None:
            settings.update({key: getattr(active, key) for key in settings})
        settings.update({key: value for key, value in args.model_dump(exclude_none=True).items()})
        if settings["deadline"] and settings["deadline"] < settings["start_date"]:
            raise ToolError(CODE_INVALID_ARGS, "截止日不能早于起始日")
        plan = EnglishStudyPlanArgs(**settings)
        goal = (word_plan.goal_out(active) if active is not None
                and all(getattr(active, key) == value for key, value in settings.items())
                else word_plan.create_goal(db, user_id, plan))
    summary = f"{goal['book']} 单词，每周 {goal['target_per_week']} 词，从 {goal['start_date']} 开始"
    if goal["deadline"]:
        summary += f"，截止 {goal['deadline']}"
    return ToolOutput({"plan_id": goal["id"], "plan": plan.model_dump(mode="json"),
                       "summary": summary, "action_url": "/english"})


def page_links(data: dict) -> dict[str, str]:
    if "action_url" in data:
        return {data["action_url"]: "查看英语学习计划"}
    return {data["url"]: data["cta"]}


def append_page_links(chunks, links: dict[str, str]):
    if not links:
        return chunks

    def linked_answer():
        tail = ""
        found = set()
        for chunk in chunks:
            segment = tail + chunk
            found.update(url for url in links if f"]({url})" in segment)
            tail = segment[-84:]
            yield chunk
        missing = [f"[{cta}]({url})" for url, cta in links.items() if url not in found]
        if missing:
            yield "\n\n" + " · ".join(missing)

    return tuple(linked_answer()) if isinstance(chunks, tuple) else linked_answer()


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
    """确定性判分并通过统一证据入口与错题状态机原子幂等落库。"""
    exam_guard.guard_output(db)
    if exam_mode.active_for(db) is not None:
        raise HTTPException(409, {"code": "EXAM_ACTIVE"})

    drill = db.scalar(select(ChatDrill).where(ChatDrill.id == drill_id, ChatDrill.user_id == user_id))
    if drill is None:
        raise HTTPException(404, "未找到该重测题")

    answer_text = args.answer if isinstance(args, GradeDrillArgs) else str(args.get("answer", ""))
    used_hint = bool(args.used_hint if isinstance(args, GradeDrillArgs) else args.get("used_hint", False))
    used_answer = bool(args.used_answer if isinstance(args, GradeDrillArgs) else args.get("used_answer", False))
    sub_fp = _fingerprint(f"{answer_text}|{int(used_hint)}|{int(used_answer)}")

    if drill.submission_fingerprint is not None or drill.result_json is not None:
        if drill.submission_fingerprint == sub_fp and drill.result_json:
            return DrillGrade.model_validate(drill.result_json)
        raise HTTPException(409, {"code": "DRILL_ALREADY_SUBMITTED", "message": "该重测题已提交，不能用不同内容重复提交"})
    if drill.expires_at < now():
        raise HTTPException(410, "重测题已过期，请重新拉取")

    question = db.scalar(select(Question).where(Question.id == drill.question_id, Question.user_id == user_id))
    if question is None:
        raise HTTPException(404, "题目不存在")
    current_q_fp = _fingerprint(f"{question.id}:{question.stem}:{question.answer}")
    if drill.question_fingerprint and drill.question_fingerprint != current_q_fp:
        raise HTTPException(409, {"code": "DRILL_SNAPSHOT_STALE", "message": "原题内容已变更，请重新拉取重测题"})

    claimed = db.execute(
        update(ChatDrill)
        .where(
            ChatDrill.id == drill.id, ChatDrill.user_id == user_id,
            ChatDrill.submission_fingerprint.is_(None), ChatDrill.result_json.is_(None),
        )
        .values(submission_fingerprint=sub_fp)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.refresh(drill)
        if drill.submission_fingerprint == sub_fp and drill.result_json:
            return DrillGrade.model_validate(drill.result_json)
        raise HTTPException(409, {"code": "DRILL_ALREADY_SUBMITTED", "message": "该重测题已提交，不能用不同内容重复提交"})

    submitted_at = now()
    correct = _is_correct(question, answer_text)
    independent = compute_independence(used_hint=used_hint, used_answer=used_answer)
    points = points_for_question(db, question)
    point_ids = [point.id for point in points]
    evidence_ids: list[str] = []
    for point in points:
        ev = add_evidence(
            db, point, source="review", dedupe_key=f"chat_drill:{drill.id}:{point.id}",
            correct=correct, independent=independent, used_hint=used_hint, used_answer=used_answer,
            question_id=question.id, created_at=submitted_at, difficulty=question.difficulty,
            detail=sanitize_evidence_detail({
                "origin_table": "chat_drills", "origin_id": drill.id, "subtype": "chat_drill",
                "question_id": question.id, "knowledge_point_id": point.id,
            }),
        )
        recompute_understanding(db, point, backfill=False)
        evidence_ids.append(ev.id)

    redo_verified = record_chat_drill_outcome(
        db, user_id, drill_id=drill.id, question=question, answer=answer_text,
        correct=correct, independent=independent, evidence_ids=evidence_ids,
        point_ids=point_ids, occurred_at=submitted_at,
    )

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
    """保存对话笔记或复习卡草稿，不覆盖定稿或修改掌握度。"""
    _check_not_exam(db)
    exam_mode.lock(db)
    if exam_mode.active_for(db) is not None:
        raise ToolError(CODE_FORBIDDEN, "考试进行中，暂不支持该动作")
    if args.kind == "note":
        subject_id = None
        note_id = None
        point_ids = args.point_ids or []
        first_point_id = point_ids[0] if point_ids else None
        if first_point_id:
            subjects = dict(db.execute(select(KnowledgePoint.id, KnowledgePoint.subject_id).where(
                KnowledgePoint.id.in_(point_ids), KnowledgePoint.user_id == user_id,
            )).all())
            if any(point_id not in subjects for point_id in point_ids):
                raise ToolError(CODE_FORBIDDEN, "未找到指定知识点")
            subject_id = subjects[first_point_id]
        if args.lesson_id:
            lesson = db.scalar(select(CourseLesson).where(CourseLesson.id == args.lesson_id, CourseLesson.user_id == user_id))
            if lesson is None:
                raise ToolError(CODE_FORBIDDEN, "未找到指定讲次")
            course = db.scalar(select(Course).where(Course.id == lesson.course_id, Course.user_id == user_id))
            subject_id = course.subject_id if course else None
            if course is not None and subject_id is not None:
                chapter_key = f"lesson:{args.lesson_id}"
                note = db.scalar(select(AiNote).where(
                    AiNote.user_id == user_id, AiNote.chapter_key == chapter_key, AiNote.status == "draft",
                ))
                if note is None:
                    note = AiNote(user_id=user_id, chapter_key=chapter_key, status="draft")
                    db.add(note)
                note.subject_id = subject_id
                note.course_id = course.id
                note.lesson_id = args.lesson_id
                note.title = args.title
                note.content_json = {"markdown": args.content, "source": "chat_draft"}
                note.citations_json = []
                note.scope_json = {"point_ids": point_ids}
                db.flush()
                note_id = note.id
        event = LearningEvent(
            user_id=user_id, subject_id=subject_id, kind="note", knowledge_point_id=first_point_id,
            detail={"text": args.content, "title": args.title, "target": "note",
                    **({"draft_id": note_id} if note_id else {})},
        )
        db.add(event)
        db.flush()
        event.idempotency_key = f"agent-draft-note:{event.id}"
        draft_id = note_id or event.id
        emit_domain_signal(
            db, user_id, origin_kind="chat_save", origin_key=f"chat_draft:{event.id}",
            focus_key=first_point_id or f"note:{draft_id}", subject_id=subject_id, point_ids=point_ids,
        )
        db.commit()
        if not db.info.get("agent_action"):
            _sync_workspace(args.title, args.content)
        return ToolOutput(DraftOut(draft_id=draft_id, kind="note").model_dump(mode="json"))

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
    prompt = None
    if args.kind == "prompt":
        label, prompt = (args.label or "").strip(), (args.prompt or "").strip()
        if not label or not prompt or args.reason_code != "follow_up_prompt":
            raise ToolError(CODE_INVALID_ARGS, "建议气泡需提供非空标签和提示，并使用 follow_up_prompt")
        route = "#prompt"
    elif args.kind == "lesson" and args.target_id:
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
        prompt=prompt,
    )
    return ToolOutput({"item": action.model_dump(mode="json", exclude={"prompt"} if prompt is None else None)})


def remember_learner_memory(db: Session, user_id: str, args: RememberMemoryArgs) -> ToolOutput:
    """保存用户表达的持久学情，重复确认只更新同一条记忆，不生成证据。"""
    _check_not_exam(db)
    exam_mode.lock(db)
    if exam_mode.active_for(db) is not None:
        raise ToolError(CODE_FORBIDDEN, "考试进行中，暂不支持该动作")
    if args.subject_id and not db.scalar(select(Subject.id).where(Subject.id == args.subject_id, Subject.user_id == user_id)):
        raise ToolError(CODE_INVALID_ARGS, "未找到指定学科")
    if args.tier == "core":
        memory = add_or_reuse_memory(db, LearnerMemory(
            user_id=user_id, tier=args.tier, title=args.title, summary=args.summary, status="active",
            subject_id=args.subject_id, error_tag=(args.error_tag or "").strip()[:40] or None,
            source_ref="chat_memory",
        ), args.model_fields_set)
    else:
        memory = db.scalar(select(LearnerMemory).where(
            LearnerMemory.user_id == user_id, LearnerMemory.tier == args.tier, LearnerMemory.title == args.title,
        ).order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id).limit(1))
        if memory is None:
            memory = LearnerMemory(user_id=user_id, tier=args.tier, title=args.title, source_ref="chat_memory")
            db.add(memory)
        memory.summary = args.summary
        memory.status = "active"
        if "subject_id" in args.model_fields_set:
            memory.subject_id = args.subject_id
        if "error_tag" in args.model_fields_set:
            memory.error_tag = (args.error_tag or "").strip()[:40] or None
    db.flush()
    memory_id = memory.id
    record_observation(db, user_id, memory_id=memory_id, origin_kind="chat_memory",
                       origin_key=f"chat_memory:{memory_id}", focus_key=memory_id)
    db.commit()
    if not db.info.get("agent_action"):
        sync_memory_markdown(db, user_id)
    return ToolOutput({"memory_id": memory_id, "title": args.title, "tier": args.tier})


def extract_followup_prompt_action(
    db: Session, content: str, existing_actions: list[dict], wisdom_route: object | None = None,
) -> dict | None:
    """为正文末尾的整理邀请补建议气泡。"""
    from .agent_engine import restrict_reveal

    if len(existing_actions) >= 3 or any(item.get("kind") == "prompt" for item in existing_actions):
        return None
    offer = _FOLLOWUP_OFFER.search(content[-280:])
    if offer is None or exam_mode.active_for(db) is not None:
        return None
    if getattr(wisdom_route, "wisdom_active", False) and restrict_reveal(getattr(wisdom_route, "decision", None)):
        return None

    target = offer.group(1)
    if target in {"复习卡", "知识卡片", "卡片"}:
        label, artifact = "帮我整理成复习卡", "一张复习卡草稿"
    elif target in {"知识点", "清单"}:
        label, artifact = "帮我整理成知识点", "一份知识点清单"
    else:
        label, artifact = "帮我整理成笔记存下来", "一份笔记草稿存下来"
    return WorkspaceAction(
        kind="prompt", target_id=None, route="#prompt", label=label, reason_code="follow_up_prompt",
        prompt=f"好的，请帮我把刚才的重点整理成{artifact}",
    ).model_dump(mode="json")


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
    ("create_english_study_plan", "用户要求制定或调整英语学习计划时保存单词目标。缺省沿用现有目标，新计划默认 CET4、每周 100 词。",
     EnglishStudyPlanArgs, create_english_study_plan),
    ("navigate_to_page", "按用户意图提供站内直达链接。可用路径：" + "、".join((*_PAGE_TITLES, "/courses/{id}")),
     NavigateToPageArgs, navigate_to_page),
    ("pull_mistake_drill", "从错题/待复测库拉取隔离答案的对话内重测题", PullDrillArgs, pull_mistake_drill),
    ("grade_and_record", "对用户在对话内提交的重测答案进行确定性判分并写入学习证据", GradeDrillArgs, grade_and_record),
    ("save_note_or_card_draft", "将对话中总结的内容保存为学习档案草稿或复习卡草稿", DraftArgs, save_note_or_card_draft),
    ("suggest_workspace_actions", "推荐相关课时、自测直达卡片，或用 kind='prompt'、reason_code='follow_up_prompt' 和 label/prompt 生成当前话题的后续建议气泡", WorkspaceArgs, suggest_workspace_actions),
    ("remember_learner_memory", "记住用户明确表达的稳定学习偏好、学习进度或反复卡点；不要推断、保存敏感信息或把记忆当作掌握证据", RememberMemoryArgs, remember_learner_memory),
)
