"""学情师：按天/周聚合学习事实，用规则生成中文小结与下一步建议。

不调用模型：所有数字都来自 `learning_events` 与 `knowledge_evidence`，
文案只做事实陈述与优先级建议，数据不足时明确说“今天还没有学习记录”。
学习日按北京时间划分，与「今日任务」一致。
"""
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from ..config import get_settings
from ..models import KnowledgeEvidence, KnowledgePoint, LearningEvent, Subject, now
from .knowledge import mastery_of

BEIJING_OFFSET = timedelta(hours=8)
WEEK_DAYS = 7
MAX_WEAK = 3
STATUS_ORDER = ("未接触", "初步理解", "掌握中", "基本掌握", "熟练掌握")


def beijing_date(timestamp: datetime) -> str:
    return (timestamp + BEIJING_OFFSET).date().isoformat()


def today() -> str:
    return beijing_date(now())


def resolve_day(day: str | date | None) -> str:
    if day is None:
        return today()
    text = day.isoformat() if isinstance(day, date) else str(day).strip()
    try:
        date.fromisoformat(text)
    except ValueError:
        raise HTTPException(422, "day 必须是 YYYY-MM-DD 格式的日期")
    return text


def day_bounds(day: str) -> tuple[datetime, datetime]:
    start = datetime.fromisoformat(day) - BEIJING_OFFSET
    return start, start + timedelta(days=1)


def owned_subject(db, subject_id: str) -> Subject:
    subject = db.scalar(select(Subject).where(
        Subject.id == subject_id,
        Subject.user_id == get_settings().default_user_id,
    ))
    if subject is None:
        raise HTTPException(404, "未找到指定记录")
    return subject


def window_events(db, subject: Subject, start: datetime, end: datetime) -> list[LearningEvent]:
    return list(db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == subject.user_id,
        LearningEvent.subject_id == subject.id,
        LearningEvent.created_at >= start,
        LearningEvent.created_at < end,
    ).order_by(LearningEvent.created_at, LearningEvent.id)))


def window_evidence(db, subject: Subject, start: datetime,
                    end: datetime) -> list[KnowledgeEvidence]:
    points = select(KnowledgePoint.id).where(
        KnowledgePoint.user_id == subject.user_id,
        KnowledgePoint.subject_id == subject.id,
    )
    return list(db.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == subject.user_id,
        KnowledgeEvidence.knowledge_point_id.in_(points),
        KnowledgeEvidence.created_at >= start,
        KnowledgeEvidence.created_at < end,
    ).order_by(KnowledgeEvidence.created_at, KnowledgeEvidence.id)))


def _status_rank(status: str) -> int:
    try:
        return STATUS_ORDER.index(status)
    except ValueError:
        return 0


def weak_points(db, subject: Subject, start: datetime, end: datetime,
                limit: int = MAX_WEAK) -> list[dict]:
    """窗口内答错过的知识点：错得越多越靠前，其次看掌握状态与掌握度。"""
    wrong: dict[str, int] = {}
    for point_id, count in db.execute(select(
        LearningEvent.knowledge_point_id, func.count(),
    ).where(
        LearningEvent.user_id == subject.user_id,
        LearningEvent.subject_id == subject.id,
        LearningEvent.kind == "practice",
        LearningEvent.correct.is_(False),
        LearningEvent.knowledge_point_id.is_not(None),
        LearningEvent.created_at >= start,
        LearningEvent.created_at < end,
    ).group_by(LearningEvent.knowledge_point_id)):
        wrong[point_id] = wrong.get(point_id, 0) + count
    points = select(KnowledgePoint.id).where(
        KnowledgePoint.user_id == subject.user_id,
        KnowledgePoint.subject_id == subject.id,
    )
    for point_id, count in db.execute(select(
        KnowledgeEvidence.knowledge_point_id, func.count(),
    ).where(
        KnowledgeEvidence.user_id == subject.user_id,
        KnowledgeEvidence.knowledge_point_id.in_(points),
        KnowledgeEvidence.correct.is_(False),
        KnowledgeEvidence.created_at >= start,
        KnowledgeEvidence.created_at < end,
    ).group_by(KnowledgeEvidence.knowledge_point_id)):
        wrong[point_id] = wrong.get(point_id, 0) + count
    if not wrong:
        return []
    rows = []
    for point in db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == subject.user_id,
        KnowledgePoint.id.in_(wrong),
    )):
        rows.append({
            "knowledge_point_id": point.id,
            "name": point.name,
            "understanding_status": point.understanding_status or STATUS_ORDER[0],
            "wrong": int(wrong[point.id]),
            "mastery": mastery_of(point),
        })
    rows.sort(key=lambda item: (-item["wrong"],
                                _status_rank(item["understanding_status"]),
                                item["mastery"], item["name"]))
    return rows[:limit]


def _duration_minutes(events: list[LearningEvent]) -> float:
    milliseconds = sum((event.duration_ms or 0) for event in events)
    return round(milliseconds / 60000, 1)


def _daily_texts(*, learned_blocks: int, answered: int, correct: int, wrong: int,
                 duration: float, events: list[LearningEvent],
                 weak: list[dict], evidence_points: list[KnowledgePoint]) -> tuple[str, str]:
    if not events:
        if evidence_points:
            sample = evidence_points[0]
            return (
                f"今天还没有学习记录，但有 {len(evidence_points)} 个知识点产生了掌握证据，"
                f"例如「{sample.name}」当前为「{sample.understanding_status}」。",
                "建议从「开始学习」继续一个讲义块，把零散的复习变成完整的一次学习。",
            )
        return (
            "今天还没有学习记录。",
            "先从「开始学习」进入最近课程，完成一个讲义块、做 1 道配套题，让今天有可记录的学习事实。",
        )

    head = ""
    if learned_blocks and answered:
        head = f"今天学了 {learned_blocks} 个讲义块、做了 {answered} 道题，答对 {correct} 道"
        if wrong:
            head += f"，{wrong} 道还没做对"
    elif answered:
        head = f"今天做了 {answered} 道题，答对 {correct} 道"
        if wrong:
            head += f"，{wrong} 道还没做对"
    elif learned_blocks:
        head = f"今天学了 {learned_blocks} 个讲义块"
    else:
        head = f"今天有 {len(events)} 条学习记录"
    time_note = f"，学习约 {duration:g} 分钟" if duration else ""
    summary = f"{head}{time_note}。"
    if weak:
        names = "」「".join(item["name"] for item in weak[:2])
        summary += f"「{names}」今天还有错题，需要再练。"
    elif evidence_points:
        sample = evidence_points[0]
        summary += (f"{len(evidence_points)} 个知识点今天产生了掌握证据，"
                    f"例如「{sample.name}」当前为「{sample.understanding_status}」。")

    if wrong and weak:
        suggestion = f"建议先回看「{weak[0]['name']}」的讲解，再做 1 道同类题，并把错因写进笔记。"
    elif wrong:
        suggestion = "今天有错题还没关联到知识点，建议对照讲解把错题重做一遍，并记录错因。"
    elif answered:
        suggestion = "今天答得稳，明天先用 5 分钟复习这些知识点，再推进新课。"
    elif learned_blocks:
        suggestion = "已经听了讲解，建议立刻做 1 道配套题检验理解。"
    else:
        suggestion = "建议先完成一个讲义块的学习，再做 1 道配套题。"
    return summary, suggestion


def daily_summary(db, subject_id: str, day: str | date | None = None) -> dict:
    subject = owned_subject(db, subject_id)
    resolved = resolve_day(day)
    start, end = day_bounds(resolved)
    events = window_events(db, subject, start, end)
    practice = [event for event in events if event.kind == "practice"]
    answered = len(practice)
    correct = sum(1 for event in practice if event.correct is True)
    wrong = sum(1 for event in practice if event.correct is False)
    learned_blocks = len({event.block_id for event in events if event.block_id})
    duration = _duration_minutes(events)
    weak = weak_points(db, subject, start, end)
    evidence = window_evidence(db, subject, start, end)
    evidence_points = []
    if evidence:
        identifiers = {row.knowledge_point_id for row in evidence}
        evidence_points = list(db.scalars(select(KnowledgePoint).where(
            KnowledgePoint.user_id == subject.user_id,
            KnowledgePoint.id.in_(identifiers),
        ).order_by(KnowledgePoint.last_activity_at, KnowledgePoint.id)))
    summary, suggestion = _daily_texts(
        learned_blocks=learned_blocks, answered=answered, correct=correct, wrong=wrong,
        duration=duration, events=events, weak=weak, evidence_points=evidence_points,
    )
    return {
        "date": resolved,
        "learned_blocks": learned_blocks,
        "answered": answered,
        "correct": correct,
        "duration_minutes": duration,
        "summary": summary,
        "suggestion": suggestion,
        "weak_points": weak,
    }


def weekly_summary(db, subject_id: str) -> dict:
    subject = owned_subject(db, subject_id)
    end_day = today()
    start_day = (datetime.fromisoformat(end_day) - timedelta(days=WEEK_DAYS - 1)).isoformat()
    start = datetime.fromisoformat(start_day) - BEIJING_OFFSET
    end = datetime.fromisoformat(end_day) - BEIJING_OFFSET + timedelta(days=1)
    events = window_events(db, subject, start, end)
    evidence = window_evidence(db, subject, start, end)
    practice = [event for event in events if event.kind == "practice"]
    graded = [event for event in practice if event.correct is not None]
    correct = sum(1 for event in graded if event.correct is True)
    accuracy = round(correct / len(graded), 2) if graded else 0.0
    days = {beijing_date(event.created_at) for event in events}
    days |= {beijing_date(row.created_at) for row in evidence}
    weak = weak_points(db, subject, start, end)

    if not events and not evidence:
        return {
            "days_active": 0,
            "events": 0,
            "accuracy": 0.0,
            "weak_points": [],
            "summary": "近 7 天还没有学习记录。",
            "suggestion": "先完成一次完整学习：听一个讲义块、做 1 道题，再回到这里看小结。",
        }

    if practice:
        summary = (f"近 7 天有 {len(days)} 天在学习，共 {len(events)} 条学习记录，"
                   f"做了 {len(practice)} 道题，正确率 {round(accuracy * 100)}%。")
    elif events:
        summary = f"近 7 天有 {len(days)} 天在学习，共 {len(events)} 条学习记录，还没有做题记录。"
    else:
        summary = (f"近 7 天有 {len(days)} 天在复习知识点，"
                   f"共 {len(evidence)} 条掌握证据。")
    if weak:
        names = "」「".join(item["name"] for item in weak)
        summary += f"薄弱知识点主要是「{names}」。"

    if graded and accuracy < 0.6:
        suggestion = "正确率偏低，建议先把错题对应的知识点重讲一遍，再各做一道同类题。"
    elif weak:
        suggestion = f"建议优先复习「{weak[0]['name']}」，每天 1 道同类题巩固。"
    elif practice:
        suggestion = "保持节奏：每天先复习到期知识点，再学一个新块。"
    else:
        suggestion = "记录还以听讲和复习为主，建议补 1-2 道配套题，让掌握情况有证据。"

    return {
        "days_active": len(days),
        "events": len(events),
        "accuracy": accuracy,
        "weak_points": weak,
        "summary": summary,
        "suggestion": suggestion,
    }
