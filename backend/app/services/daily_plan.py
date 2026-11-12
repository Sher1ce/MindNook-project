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
一致；计划先形成全学科稳定顺序，再按学科/课程过滤展示，不按过滤重新分配预算。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    DailyTaskCompletion, IdempotentRequest, KnowledgePoint, KnowledgePointQuestion,
    LessonPoint, LectureBlock, Question, now,
)
from .knowledge import points_for_question
from .learning_suggest import resolve_learning_target
from .mistake_states import points_of, question_of, question_source, redo_due, source_out
from .profile import read_profile
from .review_queue import due_queue, is_due, review_rows
from .srs import review_date

TIMEZONE = "Asia/Shanghai"
BEIJING = timezone(timedelta(hours=8))

REVIEW_MINUTES = 3
REDO_MINUTES = 4
WATCH_MINUTES = 5
MAX_PRACTICE_QUESTIONS = 3
MAX_REASON = 160

STATUS_ORDER = ("没接触过", "见过", "能跟做", "能独立做", "熟练稳定", "能讲明白")
LEVEL_OF_STAGE = {
    "没接触过": "basic", "见过": "basic", "能跟做": "guided",
    "能独立做": "variant", "熟练稳定": "variant", "能讲明白": "variant",
}
LEVEL_RANK = {"basic": 0, "guided": 1, "variant": 2, "mixed": 3}
DIFFICULTY_LEVEL = {"easy": "basic", "medium": "guided", "hard": "variant"}
LEVEL_DIFFICULTIES = {
    "basic": {"easy"}, "guided": {"easy", "medium"},
    "variant": {"easy", "medium", "hard"}, "mixed": {"easy", "medium", "hard"},
}
DEFAULT_SECRET = "study-agent-b2-task-token"


# ---------------------------------------------------------------------------
# 错误体
# ---------------------------------------------------------------------------

def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


# ---------------------------------------------------------------------------
# 档位
# ---------------------------------------------------------------------------

def stage_of(point: KnowledgePoint | None) -> str:
    """六档；旧值（未接触/初步理解…）与未知值一律按最低档，不猜。"""
    if point is None:
        return STATUS_ORDER[0]
    value = (point.understanding_status or "").strip()
    return value if value in STATUS_ORDER else STATUS_ORDER[0]


def level_of(stage: str) -> str:
    return LEVEL_OF_STAGE.get(stage, "basic")


def allowed_difficulties(level: str) -> set[str]:
    return LEVEL_DIFFICULTIES.get(level, {"easy"})


def question_fits(question, level: str) -> bool:
    """题目难度缺失时按最低档；高于当前档位的题不排（不越档）。"""
    difficulty = (getattr(question, "difficulty", None) or "easy").strip().lower()
    if difficulty not in DIFFICULTY_LEVEL:
        difficulty = "easy"
    return difficulty in allowed_difficulties(level)


# ---------------------------------------------------------------------------
# 签名任务令牌
# ---------------------------------------------------------------------------

def _secret() -> bytes:
    settings = get_settings()
    return (getattr(settings, "task_token_secret", "") or DEFAULT_SECRET).encode("utf-8")


def _snapshot_hash(snapshot: dict) -> str:
    body = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def sign_task(user_id: str, day: date, task_id: str, minutes: int, snapshot: dict) -> str:
    payload = {"u": user_id, "d": day.isoformat(), "t": task_id, "m": int(minutes),
               "h": _snapshot_hash(snapshot), "s": snapshot}
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    raw = base64.urlsafe_b64encode(body.encode("utf-8")).decode("ascii").rstrip("=")
    signature = hmac.new(_secret(), raw.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{signature}"


def read_task_token(token: str) -> dict:
    try:
        raw, signature = (token or "").split(".", 1)
    except ValueError:
        raise error(422, "INVALID_TOKEN", "任务令牌格式不正确")
    expected = hmac.new(_secret(), raw.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(signature, expected):
        raise error(422, "INVALID_TOKEN", "任务令牌校验失败")
    try:
        padding = "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(raw + padding).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise error(422, "INVALID_TOKEN", "任务令牌内容损坏")
    if not isinstance(payload, dict):
        raise error(422, "INVALID_TOKEN", "任务令牌内容损坏")
    return payload


# ---------------------------------------------------------------------------
# 任务构造
# ---------------------------------------------------------------------------

def task_id_for(user_id: str, day: date, kind: str, key: str) -> str:
    digest = hashlib.sha1(f"{user_id}|{day.isoformat()}|{kind}|{key}".encode("utf-8"))
    return "t" + digest.hexdigest()[:16]


def _reason(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= MAX_REASON else text[:MAX_REASON - 1] + "…"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


@dataclass
class PlanTask:
    kind: str
    key: str
    reason: str
    source: dict
    target_point: str
    minutes: int
    level: str
    stage: str
    pair_id: str | None = None
    course_id: str | None = None
    lesson_id: str | None = None
    block_id: str | None = None
    subject_id: str | None = None
    question_refs: list[dict] = field(default_factory=list)
    due_at: datetime | None = None
    prerequisite_point_ids: list[str] = field(default_factory=list)
    target_point_name: str | None = None
    stage_warning: str | None = None
    day: date | None = None
    user_id: str | None = None

    def snapshot(self) -> dict:
        return {
            "kind": self.kind, "pair_id": self.pair_id, "reason": _reason(self.reason),
            "source": self.source, "target_point": self.target_point,
            "target_point_name": self.target_point_name, "minutes": int(self.minutes),
            "course_id": self.course_id, "lesson_id": self.lesson_id,
            "block_id": self.block_id, "subject_id": self.subject_id,
            "question_refs": self.question_refs, "level": self.level,
            "due_at": _iso(self.due_at),
            "prerequisite_point_ids": self.prerequisite_point_ids,
            "stage": self.stage, "target_stage": self.level,
            "stage_warning": self.stage_warning,
        }

    def out(self) -> dict:
        assert self.day is not None and self.user_id is not None
        identifier = task_id_for(self.user_id, self.day, self.kind, self.key)
        snapshot = self.snapshot()
        return {
            "id": identifier, **snapshot,
            "task_token": sign_task(self.user_id, self.day, identifier,
                                    self.minutes, snapshot),
            "status": "pending", "completed_minutes": None,
        }


def deferred(candidate_id: str, code: str, minutes: int | None, reason: str) -> dict:
    return {"candidate_id": candidate_id, "reason_code": code,
            "required_minutes": minutes, "reason": _reason(reason)}


# ---------------------------------------------------------------------------
# 候选解析
# ---------------------------------------------------------------------------

def primary_point(db: Session, question: Question | None,
                  user_id: str) -> KnowledgePoint | None:
    if question is None:
        return None
    for point in points_for_question(db, question):
        if point.user_id == user_id:
            return point
    return None


def _usable_source(source: dict | None) -> bool:
    """来源必须能定位到片段或物理页，否则不输出任务。"""
    return bool(source and (source.get("chunk_id") or source.get("page_no")))


def _questions_of_block(block: LectureBlock) -> list[dict]:
    rows = block.questions or []
    if isinstance(rows, str):
        try:
            rows = json.loads(rows)
        except ValueError:
            rows = []
    if isinstance(rows, dict):
        rows = rows.get("questions") or []
    return [row for row in rows if isinstance(row, dict)]


def block_point(db: Session, block: LectureBlock, user_id: str) -> KnowledgePoint | None:
    """块内题目自带的 knowledge_point_id 优先，其次 lesson_points，均须同用户。"""
    for row in _questions_of_block(block):
        identifier = row.get("knowledge_point_id")
        point = db.get(KnowledgePoint, identifier) if identifier else None
        if point is not None and point.user_id == user_id:
            return point
    mapping = db.scalar(select(LessonPoint).where(
        LessonPoint.lesson_id == block.lesson_id).order_by(
        LessonPoint.order_index, LessonPoint.point_id).limit(1))
    if mapping is not None:
        point = db.get(KnowledgePoint, mapping.point_id)
        if point is not None and point.user_id == user_id:
            return point
    return None


def lesson_prerequisites(db: Session, lesson_id: str, user_id: str) -> list[str]:
    """同课程更早课时映射到的知识点；多前置必须全部达标。"""
    from ..models import CourseLesson
    lesson = db.get(CourseLesson, lesson_id)
    if lesson is None:
        return []
    earlier = db.scalars(select(LessonPoint.lesson_id).join(
        CourseLesson, CourseLesson.id == LessonPoint.lesson_id,
    ).where(
        CourseLesson.course_id == lesson.course_id,
        CourseLesson.order_index < lesson.order_index,
        CourseLesson.user_id == user_id,
    ).order_by(CourseLesson.order_index, LessonPoint.order_index))
    point_ids: list[str] = []
    for earlier_id in earlier:
        for point in db.scalars(select(KnowledgePoint).join(
            LessonPoint, LessonPoint.point_id == KnowledgePoint.id,
        ).where(LessonPoint.lesson_id == earlier_id,
                KnowledgePoint.user_id == user_id).order_by(LessonPoint.order_index)):
            if point.id not in point_ids:
                point_ids.append(point.id)
    return point_ids


def unmet_prerequisites(db: Session, point_ids: list[str]) -> list[str]:
    unmet = []
    for identifier in point_ids:
        point = db.get(KnowledgePoint, identifier)
        if point is None or stage_of(point) not in ("能独立做", "熟练稳定", "能讲明白"):
            unmet.append(identifier)
    return unmet


def _question_source_or_block(db: Session, question: Question | None,
                              block: LectureBlock | None) -> dict | None:
    source = question_source(db, question)
    if _usable_source(source):
        return source
    if block is None or not (block.source_doc_ids or []):
        return None
    source = source_out(db, block.source_doc_ids[0])
    return source if _usable_source(source) else None


def practice_questions(db: Session, point: KnowledgePoint, level: str,
                       limit: int = MAX_PRACTICE_QUESTIONS) -> list[Question]:
    rows = db.scalars(select(Question).join(
        KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id,
    ).where(KnowledgePointQuestion.knowledge_point_id == point.id,
            Question.user_id == point.user_id).order_by(
        Question.ordinal, Question.id))
    picked = [question for question in rows if question_fits(question, level)]
    return picked[:limit]


def _block_questions_for_level(block: LectureBlock, level: str,
                               point_id: str | None = None) -> list[dict]:
    rows = [row for row in _questions_of_block(block) if question_fits(
        type("Probe", (), {"difficulty": row.get("difficulty")}), level)]
    if point_id is not None:
        # 一个讲义块可能覆盖多个点；只取目标点的题，缺映射的旧块按目标点处理。
        rows = [row for row in rows
                if not row.get("knowledge_point_id")
                or str(row.get("knowledge_point_id")) == str(point_id)]
    return rows[:MAX_PRACTICE_QUESTIONS]


def review_tasks(db: Session, user_id: str, day: date,
                 timestamp: datetime) -> tuple[list[PlanTask], list[dict]]:
    tasks: list[PlanTask] = []
    notes: list[dict] = []
    rows = due_queue(db, timestamp=timestamp)
    selected = {item.id for item, *_ in rows}
    for item, question, subject_id, subject_name in rows:
        point = primary_point(db, question, user_id)
        if point is None:
            notes.append(deferred(item.id, "point_unmapped", REVIEW_MINUTES,
                                  f"到期复习题《{question.stem[:20]}》还没有关联知识点，需先校准"))
            continue
        source = question_source(db, question)
        if not _usable_source(source):
            notes.append(deferred(item.id, "source_missing", REVIEW_MINUTES,
                                  f"《{point.name}》的到期复习题缺少可定位资料片段"))
            continue
        stage = stage_of(point)
        tasks.append(PlanTask(
            kind="review", key=f"review:{item.id}", minutes=REVIEW_MINUTES,
            reason=_reason(f"到期复习：《{point.name}》这道题已错过 {item.wrong_count or 1} 次，"
                           f"先按到期顺序重做"),
            source=source, target_point=point.id, target_point_name=point.name,
            level=level_of(stage), stage=stage, due_at=item.due_at,
            subject_id=subject_id or point.subject_id,
            question_refs=[{"kind": "review_item", "id": item.id,
                            "question_key": question.id}],
            day=day, user_id=user_id,
        ))
    # 因当日复习配额而没进计划的到期题也要能解释，不能静默漏项。
    for item, question, subject_id, subject_name in review_rows(db):
        if item.id in selected or not is_due(item, timestamp):
            continue
        notes.append(deferred(item.id, "quota", REVIEW_MINUTES,
                              "今天的复习配额已排满，这道到期题顺延到明天，不影响掌握度"))
    return tasks, notes


def redo_tasks(db: Session, user_id: str, day: date,
               timestamp: datetime) -> tuple[list[PlanTask], list[dict]]:
    tasks: list[PlanTask] = []
    notes: list[dict] = []
    for state in redo_due(db, user_id, timestamp):
        points = points_of(db, state)
        if not points:
            notes.append(deferred(state.id, "point_unmapped", REDO_MINUTES,
                                  "已订正错题缺少知识点关联，无法排复做"))
            continue
        point = points[0]
        question = question_of(db, state)
        block = db.get(LectureBlock, state.block_id) if state.block_id else None
        source = _question_source_or_block(db, question, block)
        if not _usable_source(source):
            notes.append(deferred(state.id, "source_missing", REDO_MINUTES,
                                  f"《{point.name}》的复做题缺少可定位资料片段"))
            continue
        stage = stage_of(point)
        tasks.append(PlanTask(
            kind="redo", key=f"redo:{state.id}", minutes=REDO_MINUTES,
            reason=_reason(f"复做核验：《{point.name}》已提交错因与订正，"
                           f"今天已过可重做时间，独立重做一次验真"),
            source=source, target_point=point.id, target_point_name=point.name,
            level=level_of(stage), stage=stage, due_at=state.redo_at,
            subject_id=state.subject_id or point.subject_id,
            block_id=state.block_id,
            question_refs=[{"kind": "mistake", "id": state.id,
                            "question_key": state.question_id or state.question_key}],
            day=day, user_id=user_id,
        ))
    return tasks, notes


def _merge_due(reviews: list[PlanTask], redos: list[PlanTask]) -> tuple[list[PlanTask], list[PlanTask]]:
    """同题 review + redo 合并成一条任务，保留双重理由，避免一天做两遍。"""
    by_question: dict[str, PlanTask] = {}
    for task in reviews:
        for ref in task.question_refs:
            key = ref.get("question_key")
            if key:
                by_question.setdefault(str(key), task)
    remaining: list[PlanTask] = []
    for task in redos:
        key = next((ref.get("question_key") for ref in task.question_refs
                    if ref.get("question_key")), None)
        target = by_question.get(str(key)) if key else None
        if target is None:
            remaining.append(task)
            continue
        target.reason = _reason(
            target.reason.rstrip("。")
            + "；本条订正也到了复做时间，完成后一并提交复做核验")
        for ref in task.question_refs:
            if ref not in target.question_refs:
                target.question_refs.append(ref)
        if task.due_at is not None and (target.due_at is None or task.due_at < target.due_at):
            target.due_at = task.due_at
    return reviews, remaining


def weak_point_practice(db: Session, user_id: str, day: date, *,
                        exclude: set[str] | None = None) -> tuple[PlanTask | None, dict | None]:
    """已映射知识点上的补练：只排当前档位允许的题，绝不越档。"""
    exclude = exclude or set()
    rows = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id,
        KnowledgePoint.understanding_status.in_(
            ("没接触过", "见过", "能跟做", "未接触", "初步理解")),
    ).order_by(KnowledgePoint.mastery, KnowledgePoint.wrong_count.desc(),
               KnowledgePoint.id).limit(20))
    for point in rows:
        if point.id in exclude:
            continue
        stage = stage_of(point)
        level = level_of(stage)
        questions = practice_questions(db, point, level, limit=1)
        if not questions:
            continue
        question = questions[0]
        source = question_source(db, question)
        if not _usable_source(source):
            continue
        return PlanTask(
            kind="practice", key=f"weak:{point.id}", minutes=4,
            reason=_reason(f"薄弱点补练：《{point.name}》当前「{stage}」，"
                           f"做一道 {level} 档题补一条新证据"),
            source=source, target_point=point.id, target_point_name=point.name,
            level=level, stage=stage,
            subject_id=point.subject_id,
            question_refs=[{"kind": "question", "id": question.id,
                            "question_key": question.id}],
            day=day, user_id=user_id,
        ), None
    return None, None


def lesson_pair(db: Session, user_id: str, day: date) -> tuple[list[PlanTask], list[dict]]:
    """当前课时的 watch + practice 原子组：装不下整组时由预算层整组延期。"""
    target = resolve_learning_target(db, user_id)
    if target is None:
        return [], []
    lesson, course, subject = target.lesson, target.course, target.subject
    blocks = list(db.scalars(select(LectureBlock).where(
        LectureBlock.lesson_id == lesson.id).order_by(
        LectureBlock.order_index, LectureBlock.id)))
    blocks = [block for block in blocks if block.status != "completed"]
    if not blocks:
        return [], [deferred(lesson.id, "source_missing", WATCH_MINUTES,
                             f"《{lesson.title}》还没有可读的讲义块")]
    # 薄弱点也走同一原子组：先补讲这段，再做配套题；只是理由措辞不同。
    block = next((item for item in blocks if item.id == target.block_id), None)
    if block is None and target.point is not None:
        for item in blocks:
            candidate = block_point(db, item, user_id)
            if candidate is not None and candidate.id == target.point.id:
                block = item
                break
    if block is None:
        block = next((item for item in blocks if _questions_of_block(item)), blocks[0])
    point = block_point(db, block, user_id)
    if point is None:
        return [], [deferred(block.id, "point_unmapped", WATCH_MINUTES + 4,
                             f"《{block.title or lesson.title}》还没有关联知识点，先校准再排任务")]
    stage = stage_of(point)
    level = level_of(stage)
    prerequisites = lesson_prerequisites(db, lesson.id, user_id)
    unmet = unmet_prerequisites(db, prerequisites)
    if unmet:
        names = [db.get(KnowledgePoint, identifier).name for identifier in unmet]
        return [], [deferred(lesson.id, "prerequisite", WATCH_MINUTES + 4,
                             f"前课知识点「{'、'.join(name or '' for name in names)}」"
                             f"还没到能独立做，先补前课再讲新课")]
    if lesson.status == "not_started" and _has_earlier_unfinished(db, lesson, user_id):
        return [], [deferred(lesson.id, "prerequisite", WATCH_MINUTES + 4,
                             "课时顺序：前课还没完成，暂不安排这节课的新授")]
    source = _question_source_or_block(db, None, block)
    if not _usable_source(source):
        return [], [deferred(block.id, "source_missing", WATCH_MINUTES + 4,
                             "讲义块缺少来源资料，无法定位到内容")]
    rows = _block_questions_for_level(block, level, point.id)
    if not rows:
        return [], [deferred(block.id, "stage", WATCH_MINUTES + 4,
                             f"《{block.title or lesson.title}》没有 {level} 档的题，"
                             f"当前「{stage}」不越档排题")]
    pair_id = "p" + hashlib.sha1(
        f"{user_id}|{day.isoformat()}|{block.id}".encode("utf-8")).hexdigest()[:12]
    practice_minutes = max(4, 3 * len(rows))
    lead = "薄弱点补讲" if target.kind == "weak_point" else "新授"
    watch = PlanTask(
        kind="watch", key=f"watch:{block.id}", minutes=WATCH_MINUTES,
        reason=_reason(f"{lead}《{lesson.title}》这段讲义：{point.name} 当前「{stage}」，"
                       f"先看这段再做题"),
        source=source, target_point=point.id, target_point_name=point.name,
        pair_id=pair_id, course_id=course.id, lesson_id=lesson.id, block_id=block.id,
        subject_id=subject.id, level=level, stage=stage,
        prerequisite_point_ids=prerequisites, day=day, user_id=user_id,
    )
    practice = PlanTask(
        kind="practice", key=f"practice:{block.id}", minutes=practice_minutes,
        reason=_reason(f"配套练习：{point.name} 档位「{stage}」，做 {len(rows)} 道 {level} 题，"
                       f"结果经统一证据才能升档"),
        source=source, target_point=point.id,
        target_point_name=point.name, pair_id=pair_id, course_id=course.id,
        lesson_id=lesson.id, block_id=block.id, subject_id=subject.id,
        question_refs=[{"kind": "block_question", "id": row.get("id"),
                        "question_key": str(row.get("id"))} for row in rows],
        level=level, stage=stage, prerequisite_point_ids=prerequisites,
        day=day, user_id=user_id,
    )
    return [watch, practice], []


def _has_earlier_unfinished(db: Session, lesson, user_id: str) -> bool:
    from ..models import CourseLesson
    earlier = db.scalars(select(CourseLesson).where(
        CourseLesson.course_id == lesson.course_id,
        CourseLesson.order_index < lesson.order_index,
        CourseLesson.user_id == user_id,
    ))
    return any(item.status != "completed" for item in earlier)


# ---------------------------------------------------------------------------
# 计划组装
# ---------------------------------------------------------------------------

def build_daily_plan(db: Session, *, user_id: str, day: date | None = None,
                     subject_id: str | None = None,
                     course_id: str | None = None) -> dict:
    timestamp = now()
    day = day or review_date(timestamp)
    budget = max(1, int(read_profile(db).daily_minutes or 30))
    completions = list(db.scalars(select(DailyTaskCompletion).where(
        DailyTaskCompletion.user_id == user_id, DailyTaskCompletion.day == day,
    ).order_by(DailyTaskCompletion.completed_at, DailyTaskCompletion.task_id)))
    completed_ids = {row.task_id for row in completions}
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
    for group in groups:
        # 已完成的任务从候选里剔除（不重复扣分钟）；配对里剩一半时另一半仍然保留。
        identifiers = [task_id_for(user_id, day, task.kind, task.key) for task in group]
        open_tasks = [task for task, identifier in zip(group, identifiers)
                      if identifier not in completed_ids]
        if not open_tasks:
            continue
        required = sum(task.minutes for task in open_tasks)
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
    # 分钟汇总是全日口径：先算完整个计划再按学科/课程过滤展示，不为过滤重新分预算。
    total_minutes = completed_minutes + sum(task["minutes"] for task in pending)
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
    return max(1, int(read_profile(db).daily_minutes or 30))


def _save_claim(db: Session, user_id: str, key: str | None, fingerprint: str,
                response: dict) -> None:
    if key is None:
        return
    from ..models import new_id
    db.add(IdempotentRequest(
        user_id=user_id, scope="plan_complete", key=key, payload_hash=fingerprint,
        token=new_id(), status="completed", response=response,
        lease_expires_at=now() + timedelta(minutes=15),
    ))
