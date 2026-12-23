"""Read-only mastery overview, scoped to the current user's points and evidence.

Understanding status is maintained by knowledge_evidence when answers are saved.
Heat follows that status; evidence supplies counts and the rolling seven-day rate.
Accuracy is a percentage of graded evidence, or None when there is no evidence.
"""
from datetime import timedelta, timezone
from collections import defaultdict
from fastapi import HTTPException
from ...models import Course,Document,KnowledgePoint as Point,KnowledgePointQuestion as Link,KnowledgeEvidence as Evidence,LearningEvent,Question,ReviewItem,LearnerProfile
from ..platform.auth_context import current_user_id
from .profile import effective_profile, history, subject_card
from .memory_lifecycle import is_formal_success

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ...models import KnowledgeEvidence, KnowledgePoint, Subject, now
from ..materials.documents import owned
from .knowledge_evidence import STATUSES
from .mastery_policy import is_weak


def mastery_map(db: Session, user_id: str, subject_id: str | None = None) -> dict:
    if subject_id:
        owned(db, Subject, subject_id)

    subject_query = select(Subject).where(Subject.user_id == user_id)
    if subject_id:
        subject_query = subject_query.where(Subject.id == subject_id)
    subjects = [{"id": row.id, "name": row.name, "total": 0,
                 "levels": dict.fromkeys(STATUSES, 0)}
                for row in db.scalars(subject_query.order_by(Subject.created_at, Subject.id))]
    groups = {row["id"]: row for row in subjects}

    end = now()
    recent = (KnowledgeEvidence.created_at >= end - timedelta(days=7)) & (KnowledgeEvidence.created_at <= end)
    evidence = select(
        KnowledgeEvidence.knowledge_point_id.label("point_id"),
        func.count().label("count"),
        func.sum(case((KnowledgeEvidence.correct.is_(False), 1), else_=0)).label("wrong"),
        func.max(KnowledgeEvidence.created_at).label("last_at"),
        func.sum(case((recent & KnowledgeEvidence.correct.is_not(None), 1), else_=0)).label("recent_count"),
        func.sum(case((recent & KnowledgeEvidence.correct.is_(True), 1), else_=0)).label("recent_correct"),
    ).where(KnowledgeEvidence.user_id == user_id).group_by(KnowledgeEvidence.knowledge_point_id).subquery()
    query = select(
        KnowledgePoint, evidence.c.count, evidence.c.wrong, evidence.c.last_at,
        evidence.c.recent_count, evidence.c.recent_correct,
    ).outerjoin(Subject, Subject.id == KnowledgePoint.subject_id).outerjoin(
        evidence, evidence.c.point_id == KnowledgePoint.id,
    ).where(KnowledgePoint.user_id == user_id,
            or_(KnowledgePoint.subject_id.is_(None), Subject.user_id == user_id))
    if subject_id:
        query = query.where(KnowledgePoint.subject_id == subject_id)

    points = []
    recent_count = recent_correct = 0
    for point, count, wrong, last_at, count_7d, correct_7d in db.execute(
        query.order_by(KnowledgePoint.created_at, KnowledgePoint.id)
    ):
        if point.subject_id not in groups:
            group = {"id": None, "name": "未归属学科", "total": 0, "levels": dict.fromkeys(STATUSES, 0)}
            groups[None] = group
            subjects.append(group)
        group = groups[point.subject_id]
        status = point.understanding_status if point.understanding_status in STATUSES else STATUSES[0]
        group["total"] += 1
        group["levels"][status] += 1
        activity = max(stamp for stamp in (point.last_activity_at, last_at) if stamp is not None)
        points.append({
            "id": point.id, "name": point.name, "subject_id": point.subject_id,
            "subject_name": group["name"], "status": status, "evidence_count": count or 0,
            # Stored wrong_count includes older practice without evidence; don't double count.
            "wrong_count": max(point.wrong_count, wrong or 0),
            "last_activity_at": activity.replace(tzinfo=timezone.utc).isoformat(),
            "heat": STATUSES.index(status),
        })
        recent_count += count_7d or 0
        recent_correct += correct_7d or 0

    candidates = sorted((point for point in points if is_weak(point["status"])),
                        key=lambda point: (point["heat"], -point["wrong_count"], point["id"]))
    weak = [{key: point[key] for key in ("id", "name", "subject_name", "status", "wrong_count")} | {
        "reason": (f"累计答错 {point['wrong_count']} 次，建议优先复习" if point["wrong_count"] else
                   "还没有开始，建议先学习基础概念" if point["heat"] == 0 else "尚不能独立做，建议继续独立练习"),
    } for point in candidates[:10]]
    return {"subjects": subjects, "points": points, "weak": weak, "summary": {
        "total": len(points), "mastered": sum(point["heat"] >= 3 for point in points),
        "learning": sum(0 < point["heat"] < 3 for point in points),
        "untouched": sum(point["heat"] == 0 for point in points),
        "accuracy_7d": round(recent_correct / recent_count * 100, 1) if recent_count else None,
    }}


LABELS = {
    "hypothesis_created": ("发现待验证薄弱点", "warning", "首次独立作答出错"),
    "cross_verified": ("交叉验证", "info", "不同题族的独立作答支持同一判断"),
    "false_mastery_rejected": (
        "未计入晋级",
        "warning",
        "提示、查看答案、猜测或重复复测不计入晋级",
    ),
    "belief_overturned": ("重新评估", "warning", "独立复测改变了此前判断"),
    "mastery_promoted": ("掌握度提升", "success", "独立作答满足晋级条件"),
    "disputed_flagged": ("需要验证", "warning", "新证据与原判断冲突，请换题验证"),
}


def valid(e):
    return (
        e.source in ("quiz", "photo", "review")
        and e.correct is not None
        and e.independent is True
        and not e.used_hint
        and not e.used_answer
        and (e.detail or {}).get("confidence_level") not in ("guessed","eliminated")
        and (e.detail or {}).get("self_reported_guess") not in (True,"guess")
        and (e.detail or {}).get("promotion_eligible", e.source != "review")
    )


def evolve(db, p, e):
    if e.correct is None or e.source not in ("quiz", "photo", "review"):
        return
    previous = list(
        db.scalars(
            select(Evidence)
            .where(
                Evidence.user_id == p.user_id,
                Evidence.knowledge_point_id == p.id,
                Evidence.id != e.id,
                Evidence.created_at <= e.created_at,
            )
            .order_by(Evidence.created_at.desc(), Evidence.id.desc())
        )
    )
    prior = next((x for x in previous if valid(x)), None)
    if valid(e) and e.detail.get("family_id") and not e.detail.get("legacy"):
        from .profile import calibrate_difficulty
        calibrate_difficulty(db,p,[e]+[x for x in previous if valid(x)])
    kinds = []
    if not valid(e):
        kinds.append("false_mastery_rejected")
    elif prior and prior.correct != e.correct:
        kinds.append("disputed_flagged" if not e.correct else "belief_overturned")
    elif prior and (prior.detail or {}).get("family_id") != (e.detail or {}).get("family_id"):
        kinds.append("cross_verified")
    elif not prior and not e.correct:
        kinds.append("hypothesis_created")
    if (valid(e) and not e.correct and prior and not prior.correct
            and next((x.correct for x in previous if valid(x) and x.id != prior.id), False)):
        kinds.append("belief_overturned")
    if is_formal_success(e):
        from .knowledge_evidence import calculate_understanding

        if (
            calculate_understanding(previous, p.explained_at)["understanding_status"]
            != calculate_understanding(previous + [e], p.explained_at)[
                "understanding_status"
            ]
        ):
            kinds.append("mastery_promoted")
    for kind in kinds:
        db.add(
            LearningEvent(
                user_id=p.user_id,
                subject_id=p.subject_id,
                knowledge_point_id=p.id,
                kind="wisdom_evolution",
                created_at=e.created_at,
                detail=dict(
                    kind=kind,
                    evidence_ids=[e.id] + ([prior.id] if prior else []),
                ),
                idempotency_key=f"evolution:{e.id}:{kind}",
            )
        )


def due(db, uid, sid):
    stmt = (
        select(func.count())
        .select_from(ReviewItem)
        .where(
            ReviewItem.user_id == uid,
            ReviewItem.status == "learning",
            ReviewItem.due_at <= now(),
        )
    )
    if sid:
        linked = (
            select(Link.question_id)
            .join(Point)
            .where(Point.user_id == uid, Point.subject_id == sid)
        )
        docs = select(Document.id).where(
            Document.user_id == uid, Document.subject_id == sid
        )
        stmt = stmt.where(
            ReviewItem.question_id.in_(linked) | ReviewItem.document_id.in_(docs)
        )
    return db.scalar(stmt)


class LearningDecisionService:
    def __init__(self, db, sid=None, course_id=None):
        uid = current_user_id()
        self.db, self.uid, self.sid = db, uid, sid
        self.nodes = []
        self.events = {}
        self.by_id = {}
        rows = history(db)
        self.profile = effective_profile(
            db, {"subject": sid, "course": course_id}, rows=rows
        )
        points = (
            select(Point, Subject.name)
            .outerjoin(
                Subject, (Subject.id == Point.subject_id) & (Subject.user_id == uid)
            )
            .where(Point.user_id == uid)
        )
        ev = select(Evidence).where(Evidence.user_id == uid)
        if sid:
            points = points.where(Point.subject_id == sid)
            ev = ev.join(Point).where(Point.subject_id == sid, Point.user_id == uid)
        grouped = defaultdict(list)
        for e in db.scalars(
            ev.order_by(Evidence.created_at.desc(), Evidence.id.desc())
        ):
            grouped[e.knowledge_point_id].append(e)
            self.events[e.id] = e
        for p, subject in db.execute(points.order_by(Point.id)):
            items = grouped[p.id]
            facts = [e for e in items if valid(e)]
            tier = (
                STATUSES.index(p.understanding_status)
                if p.understanding_status in STATUSES
                else 0
            )
            state = "candidate"
            if facts:
                if facts[0].correct:
                    state = "resolved"
                    if tier >= 4 and (now() - facts[0].created_at).days >= 90:
                        state = "archived"
                elif len(facts) > 1:
                    state = "disputed" if facts[1].correct else "active"
            ctx = {
                "subject": p.subject_id,
                "knowledge_point": p.id,
                "course": course_id,
            }
            hidden = (
                effective_profile(db, ctx, rows=rows)["suppressed_weaknesses"]
                if rows
                else []
            )
            weak = bool(facts and not facts[0].correct)
            node = dict(
                id=p.id,
                title=p.name,
                subject_name=subject,
                state=state,
                mastery_tier=tier,
                mastery_label=STATUSES[tier],
                confidence=round(
                    (1 + sum(x.correct == facts[0].correct for x in facts))
                    / (2 + len(facts)),
                    3,
                ),
                evidence_count=len(items),
                suppressed=p.id in hidden or p.name in hidden,
                last_verified_at=facts[0].created_at if facts else None,
                evidence_ids=[x.id for x in facts[:3]],
                decision="verify"
                if state in ("candidate", "disputed")
                else "relearn"
                if weak
                else "review",
                reason="最近独立作答出错"
                if weak
                else "独立作答通过"
                if facts
                else "暂无独立证据",
            )
            self.nodes.append(node)
            self.by_id[p.id] = node
        self.active_weaknesses = [
            n
            for n in self.nodes
            if n["state"] in ("active", "disputed") and not n["suppressed"]
        ]

    def report(self):
        db, uid = self.db, self.uid
        timeline = []
        events = list(
            db.scalars(
                select(LearningEvent)
                .where(
                    LearningEvent.user_id == uid,
                    LearningEvent.kind == "wisdom_evolution",
                )
                .order_by(LearningEvent.created_at.desc(), LearningEvent.id.desc())
            )
        )
        ids = {e.question_id for e in self.events.values() if e.question_id}
        stems = dict(
            db.execute(
                select(Question.id, func.substr(Question.stem, 1, 100)).where(
                    Question.user_id == uid, Question.id.in_(ids)
                )
            ).all()
        )
        for event in events:
            n = self.by_id.get(event.knowledge_point_id)
            if not n:
                continue
            kind = event.detail["kind"]
            title, tone, description = LABELS[kind]
            items = [
                dict(
                    id=e.id,
                    source=e.source,
                    question_stem=stems.get(e.question_id, ""),
                    used_hint=e.used_hint,
                    occurred_at=e.created_at,
                    question_preview=stems.get(e.question_id, ""),
                    is_correct=e.correct,
                    independent=e.independent,
                    hint_used=e.used_hint,
                    created_at=e.created_at,
                )
                for key in event.detail["evidence_ids"]
                if (e := self.events.get(key))
            ]
            timeline.append(
                dict(
                    id=event.id,
                    kind=kind,
                    event_type=kind,
                    evidence=items,
                    knowledge_point_id=n["id"],
                    knowledge_point_name=n["title"],
                    summary=description,
                    badge=title,
                    tone=tone,
                    title=title,
                    description=description,
                    knowledge_point=n["title"],
                    subject_name=n["subject_name"],
                    created_at=event.created_at,
                    evidence_items=items,
                )
            )
        states = [n["state"] for n in self.nodes]
        summary = dict(
            active_weaknesses=len(self.active_weaknesses),
            disputed_count=states.count("disputed"),
            resolved_count=states.count("resolved"),
            mastered_count=sum(
                n["mastery_tier"] >= 4 and n["state"] != "disputed" for n in self.nodes
            ),
            due_review_count=due(db, uid, self.sid),
            total_evidence=len(self.events),
        )
        summary.update(
            active_weak_points=summary["active_weaknesses"],
            due_retest_count=summary["due_review_count"],
            total_evidence_count=summary["total_evidence"],
            mastered_transitions=sum(x["kind"] == "mastery_promoted" for x in timeline),
        )
        return dict(
            subject_id=self.sid,
            knowledge_points=[
                dict(
                    n,
                    name=n["title"],
                    status=n["state"],
                    mastery_level=n["mastery_tier"],
                )
                for n in self.nodes
            ],
            summary=summary,
            timeline=timeline,
            nodes=self.nodes,
            active_weaknesses=self.active_weaknesses,
            effective_profile=self.profile,
        )


STAGES = {
    "general_english": ["CET-4", "CET-6", "考研英语", "IELTS", "TOEFL"],
    "general_math": ["高等数学", "线性代数", "概率论"],
    "general_cs": ["程序设计", "数据结构", "操作系统"],
    "custom": [],
}


def workspace(db, sid, stage=None, blocks=None, *, notebook_mode=None):
    from .notebook import notebook_contents
    uid = current_user_id()
    s = db.scalar(select(Subject).where(Subject.id == sid, Subject.user_id == uid))
    if not s:
        raise HTTPException(404, "学科不存在")
    profile = db.get(LearnerProfile, uid)
    english = profile.english_stage if profile else None
    card = subject_card(s, s.stage or english, None)
    kind = card["kind"]
    stages = STAGES[kind]
    aliases = dict(
        zip(STAGES["general_english"], ["cet4", "cet6", "kaoyan", "ielts", "toefl"])
    )
    if kind == "general_english":
        canonical = {v: k for k, v in aliases.items()}
        stage = canonical.get(stage, stage)
        english = canonical.get(english, english)
    if stage is not None:
        if stages and stage not in stages:
            raise HTTPException(422, "不支持该阶段")
        s.stage = stage
    layout = s.layout_json or {}
    if isinstance(s.layout_json, list):
        layout = {"blocks": s.layout_json}
    if notebook_mode is not None:
        layout = {**layout, "notebook_mode": notebook_mode}
    if blocks is not None:
        if len({b.key for b in blocks}) != len(blocks):
            raise HTTPException(422, "模块重复")
        layout = {**layout, "blocks": [
            dict(b.model_dump(), label=b.label or b.key)
            for b in sorted(blocks, key=lambda x: x.order)
        ]}
    if blocks is not None or notebook_mode is not None:
        s.layout_json = layout
    if blocks is not None or stage is not None or notebook_mode is not None:
        db.commit()
        card = subject_card(s, s.stage or english, None)
    default = [
        dict(key=k, label=v, enabled=True, order=i)
        for i, (k, v) in enumerate(
            [
                ("learning_path", "课程"),
                ("materials", "资料"),
                ("formula_cards", "公式速查卡"),
                ("mistake_retest", "错题复测"),
                ("paper_reading", "论文精读"),
                ("exam_countdown", "备考倒计时"),
            ]
        )
    ]
    courses = [
        dict(id=c.id, title=c.title, status=c.status)
        for c in db.scalars(
            select(Course)
            .where(Course.user_id == uid, Course.subject_id == sid)
            .order_by(Course.id)
        )
    ]
    current = s.stage or (
        english
        if english in stages and kind == "general_english"
        else next(iter(stages), None)
    )
    blocks = layout.get("blocks") if isinstance(layout.get("blocks"), list) else default
    weak = LearningDecisionService(db, sid).active_weaknesses
    return dict(
        **notebook_contents(db, uid, sid),
        notebook_mode="project" if layout.get("notebook_mode") == "project" else "study",
        track_type=kind,
        stage=aliases.get(current, current),
        layout=[dict(b, title=b["label"]) for b in blocks],
        weak_points=[dict(n, name=n["title"]) for n in weak],
        subject=card,
        kind=kind,
        current_stage=current,
        available_stages=stages,
        layout_blocks=blocks,
        active_weaknesses=weak,
        courses=courses,
        materials_count=db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.user_id == uid, Document.subject_id == sid)
        ),
        due_review_count=due(db, uid, sid),
    )
