"""学情师：按天/周聚合学习事实，用规则生成中文小结与下一步建议。

不调用模型：聚合学习记录、掌握证据、错题状态和前置依赖，
文案只做事实陈述与优先级建议，数据不足时明确提示。
学习日按北京时间划分，与「今日任务」一致。
"""
from collections import Counter
from collections.abc import Set
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from ..config import get_settings
from ..models import (
    BlockAttempt, Course, KnowledgeEvidence, KnowledgePoint, LearningEvent, LectureBlock,
    MistakeState, Subject, now,
)
from . import knowledge_path, mistake_states
from .mastery_policy import is_weak, level_index, progress_percent, weak_points as policy_weak_points
from .knowledge_evidence import STATUSES as STATUS_ORDER

BEIJING_OFFSET = timedelta(hours=8)
WEEK_DAYS = 7
MAX_WEAK = 3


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


def weak_points(db, subject: Subject, start: datetime, end: datetime,
                limit: int = MAX_WEAK) -> list[dict]:
    """Current six-level weak set, annotated with errors in the requested window."""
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
    rows = []
    for point in policy_weak_points(db, subject_id=subject.id, user_id=subject.user_id):
        rows.append({
            "knowledge_point_id": point.id,
            "name": point.name,
            "understanding_status": point.understanding_status or STATUS_ORDER[0],
            "wrong": int(wrong.get(point.id, 0)),
            "mastery": progress_percent(point),
        })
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
            "weak_points": weak,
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


def _weekly_rate(correct: int, graded: int) -> float | None:
    return round(correct / graded * 100, 1) if graded else None


def _weekly_stats(events, evidence, legacy, points) -> dict:
    """Rates use percentages; pending grades never enter the denominator."""
    practice = [event for event in events if event.kind == "practice"]
    answers = [*practice, *legacy]
    correct = sum(row.correct is True for row in answers)
    wrong = sum(row.correct is False for row in answers)
    days = {beijing_date(row.created_at) for row in [*events, *evidence, *legacy]}
    stats = {
        "has_records": bool(days), "learning_days": len(days),
        "learned_blocks": len({event.block_id for event in events
                               if event.kind == "lecture" and event.block_id}),
        "answered": len(answers), "correct": correct, "wrong": wrong,
        "pending": len(answers) - correct - wrong,
        "accuracy": _weekly_rate(correct, correct + wrong),
    }
    for kind in ("check", "retention"):
        rows = [event for event in events if event.kind == kind]
        graded = sum(row.correct is not None for row in rows)
        passed = sum(row.correct is True for row in rows)
        stats.update({f"{kind}_count": len(rows), f"{kind}_graded": graded,
                      f"{kind}_passed": passed,
                      f"{kind}_pass_rate": _weekly_rate(passed, graded)})
    wrong_by_point: dict[str, int] = {}
    for row in [*events, *evidence]:
        if row.correct is False and row.knowledge_point_id in points:
            key = row.knowledge_point_id
            wrong_by_point[key] = wrong_by_point.get(key, 0) + 1
    weak = [{"knowledge_point_id": point.id, "subject_id": point.subject_id,
             "name": point.name, "wrong": wrong_by_point.get(point.id, 0),
             "understanding_status": point.understanding_status or STATUS_ORDER[0],
             "mastery": progress_percent(point)}
            for point in sorted(points.values(), key=lambda p: (level_index(p), -p.wrong_count, p.id))
            if is_weak(point)]
    stats["weak_points"] = weak[:MAX_WEAK]
    return stats


def _weekly_error_tags(db, user_id: str, subject_id: str | None, point_ids: Set[str],
                       start: datetime, end: datetime) -> list[dict]:
    rows = db.execute(select(
        MistakeState.subject_id, MistakeState.point_ids, MistakeState.error_tag, MistakeState.cause,
    ).where(
        MistakeState.user_id == user_id,
        MistakeState.updated_at >= start, MistakeState.updated_at < end,
    ))
    counts = Counter(
        mistake_states.resolve_error_tag(tag, cause)
        for mistake_subject, mistake_points, tag, cause in rows
        if (subject_id is not None and mistake_subject == subject_id)
        or not point_ids.isdisjoint(mistake_points or ())
    )
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [{"tag": tag, "label": mistake_states.ERROR_TAG_LABELS[tag], "count": count}
            for tag, count in ranked[:3]]


def _weekly_bottlenecks(db, user_id: str, subject_id: str | None) -> list[dict]:
    try:
        paths = knowledge_path.recommended_learning_paths(db, user_id, subject_id=subject_id, limit=3)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        return []
    return [item.model_dump(include={"id", "name", "subject_id", "understanding_status",
                                     "blocked_weak_count"}) for item in paths]


def weekly_report(db, subject_id: str | None = None) -> dict:
    """Read-only seven Beijing-day report, optionally grouped across owned subjects."""
    subject_id = subject_id or None
    subjects = ([owned_subject(db, subject_id)] if subject_id else list(db.scalars(
        select(Subject).where(Subject.user_id == get_settings().default_user_id)
        .order_by(Subject.name, Subject.id))))
    user_id = get_settings().default_user_id
    subject_ids = [subject.id for subject in subjects]
    until = today()
    since = (date.fromisoformat(until) - timedelta(days=WEEK_DAYS - 1)).isoformat()
    start, _ = day_bounds(since)
    _, end = day_bounds(until)
    previous_start = start - timedelta(days=WEEK_DAYS)
    points = {point.id: point for point in db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id.in_(subject_ids),
    ))}
    all_events = list(db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == user_id, LearningEvent.subject_id.in_(subject_ids),
        LearningEvent.created_at >= previous_start, LearningEvent.created_at < end,
    ).order_by(LearningEvent.created_at, LearningEvent.id)))
    evidence = list(db.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == user_id,
        KnowledgeEvidence.knowledge_point_id.in_(points),
        KnowledgeEvidence.created_at >= start, KnowledgeEvidence.created_at < end,
    )))
    # Legacy block attempts count once; canonical events also preserve pending grades.
    attempts = list(db.execute(select(BlockAttempt, Course.subject_id).join(
        LectureBlock, BlockAttempt.block_id == LectureBlock.id,
    ).join(Course, LectureBlock.course_id == Course.id).where(
        BlockAttempt.user_id == user_id, Course.user_id == user_id,
        Course.subject_id.in_(subject_ids), BlockAttempt.created_at >= previous_start,
        BlockAttempt.created_at < end,
    )))
    linked = set(db.scalars(select(LearningEvent.detail["attempt_id"].as_string()).where(
        LearningEvent.user_id == user_id, LearningEvent.kind == "practice",
        LearningEvent.detail["attempt_id"].as_string().in_([row.id for row, _ in attempts]),
    ))) if attempts else set()
    legacy = [(row, sid) for row, sid in attempts if row.id not in linked]
    events = [row for row in all_events if row.created_at >= start]
    current_legacy = [(row, sid) for row, sid in legacy if row.created_at >= start]
    stats = _weekly_stats(events, evidence, [row for row, _ in current_legacy], points)
    previous = _weekly_stats([row for row in all_events if row.created_at < start], [],
                             [row for row, _ in legacy if row.created_at < start], points)
    stats.update({"since": since, "until": until, "previous_accuracy": previous["accuracy"],
                  "accuracy_change": (round(stats["accuracy"] - previous["accuracy"], 1)
                                      if stats["accuracy"] is not None
                                      and previous["accuracy"] is not None else None)})
    stats["subjects"] = [{
        "subject_id": subject.id, "subject_name": subject.name,
        **_weekly_stats([row for row in events if row.subject_id == subject.id],
                        [row for row in evidence if points[row.knowledge_point_id].subject_id == subject.id],
                        [row for row, sid in current_legacy if sid == subject.id],
                        {key: point for key, point in points.items() if point.subject_id == subject.id}),
    } for subject in subjects]
    error_tags = _weekly_error_tags(db, user_id, subject_id, points.keys(), start, end)
    bottlenecks = _weekly_bottlenecks(db, user_id, subject_id)
    stats.update(top_error_tags=error_tags, prerequisite_bottlenecks=bottlenecks)

    if not stats["has_records"]:
        highlights = ["本周还没有学习记录。", "完成一次学习后，这里会展示本周进展。"]
    else:
        progress = (f"本周通过了 {stats['retention_passed']} 次复测，已学内容得到巩固。"
                    if stats["retention_passed"] else
                    f"本周学习了 {stats['learning_days']} 天，完成 {stats['learned_blocks']} 个讲义块。")
        change = stats["accuracy_change"]
        if change is not None:
            trend = (f"作答正确率较前 7 天{'提升' if change > 0 else '下降'} {abs(change):g} 个百分点。"
                     if change else "作答正确率与前 7 天持平。")
        elif stats["accuracy"] is not None:
            trend = f"本周作答正确率 {stats['accuracy']:g}%；前 7 天暂无已判分作答可供比较。"
        else:
            trend = "本周暂无已判分作答，完成配套练习后再看正确率变化。"
        highlights = [progress, trend]
    weak = stats["weak_points"]
    first_bottleneck = next((item for item in bottlenecks if item["blocked_weak_count"] > 0), None)
    if first_bottleneck:
        first_step = f"先补前置知识点「{first_bottleneck['name']}」，再练习受它阻塞的薄弱知识点。"
    elif weak:
        first_step = f"优先复习「{weak[0]['name']}」，回看讲解后独立做 1 道同类题。"
    elif stats["check_pass_rate"] is not None and stats["check_pass_rate"] < 60:
        first_step = "理解检查通过率偏低，先重听薄弱讲义块，再用自己的话回答检查问题。"
    else:
        first_step = "从「今天先学这个」继续一个讲义块，并完成配套练习和理解检查。"
    second_step = ("复测通过率偏低，缩短复习间隔，回看错题对应讲义后再复测。"
                   if stats["retention_pass_rate"] is not None and stats["retention_pass_rate"] < 60
                   else "为已学内容安排隔日复测，检查能否独立作答。")
    next_steps = [first_step, second_step]

    # Local import avoids the existing learning_report -> insights dependency cycle.
    from .learning_report import inline

    def rate_text(value):
        return f"{value:g}%" if value is not None else "暂无"

    def overview(item):
        return [f"- 学习天数：{item['learning_days']} 天；讲义块：{item['learned_blocks']} 个。",
                f"- 作答：{item['answered']} 次，答对 {item['correct']} 次，待批改 {item['pending']} 次；"
                f"正确率：{rate_text(item['accuracy'])}。",
                f"- 理解检查：{item['check_count']} 次，已判定 {item['check_graded']} 次；"
                f"通过率：{rate_text(item['check_pass_rate'])}。",
                f"- 复测：{item['retention_count']} 次，已判定 {item['retention_graded']} 次；"
                f"通过率：{rate_text(item['retention_pass_rate'])}。"]

    name = subjects[0].name if subject_id else "全部学科"
    lines = [f"# {inline(name)} · 学情师周报", "", f"{since} 至 {until}（北京时间）", ""]
    if not stats["has_records"]:
        lines += ["本周还没有学习记录。", ""]
    lines += ["## 本周概览", "", *overview(stats), "", "## 本周亮点", ""]
    lines += [f"- {inline(text)}" for text in highlights]
    lines += ["", "## 薄弱知识点 Top 3", ""]
    subject_names = {subject.id: subject.name for subject in subjects}
    lines += [f"- {inline(item['name'])}（{inline(subject_names[item['subject_id']])}）："
              f"本周错误 {item['wrong']} 次。" for item in weak] or ["暂无薄弱知识点记录。"]
    lines += ["", "## 高频错因与前置卡点", ""]
    lines += ([f"- 错因：{inline(item['label'])}（{item['count']} 条）。" for item in error_tags]
              + [f"- 前置建议：{inline(item['name'])}（阻塞 {item['blocked_weak_count']} 个薄弱知识点）。"
                 for item in bottlenecks]) or ["暂无"]
    if not subject_id:
        lines += ["", "## 按学科分组", ""]
        for item in stats["subjects"]:
            lines += [f"### {inline(item['subject_name'])}", "", *overview(item), ""]
    lines += ["", "## 下一步建议", "", *[f"- {inline(text)}" for text in next_steps], "",
              "统计口径：作答包含练习事件和未关联事件的历史块作答；学习天数合并学习事件、"
              "掌握证据与历史块作答的日期。讲义块仅统计讲解记录，同一块去重。"
              "正确率和通过率只计已判定结果；暂无不等于 0%。"]
    return {"markdown": "\n".join(lines), "stats": stats,
            "highlights": highlights, "next_steps": next_steps}
