from collections import defaultdict

from sqlalchemy import select

from ...models import Document, KnowledgeEvidence
from ...models.wisdom_models import (
    DocumentProfile,
    WisdomMicroCheck,
    WisdomNodePoint,
    WisdomNodeSkill,
    WisdomProfileAnchor,
    WisdomQuestionSkill,
    WisdomSubskill,
)


def node_rows(db, uid, node_ids):
    points, skills, anchors = defaultdict(set), defaultdict(list), defaultdict(list)
    for nid, pid in db.execute(
        select(WisdomNodePoint.node_id, WisdomNodePoint.point_id).where(
            WisdomNodePoint.node_id.in_(node_ids)
        )
    ):
        points[nid].add(pid)
    for nid, skill, importance in db.execute(
        select(WisdomNodeSkill.node_id, WisdomSubskill, WisdomNodeSkill.importance)
        .join_from(
            WisdomNodeSkill,
            WisdomSubskill,
            WisdomNodeSkill.sub_skill_id == WisdomSubskill.id,
        )
        .where(WisdomNodeSkill.node_id.in_(node_ids))
    ):
        skills[nid].append((skill, importance))
    for row in db.execute(
        select(WisdomProfileAnchor, Document.title, DocumentProfile.stage)
        .join(Document, Document.id == WisdomProfileAnchor.document_id)
        .outerjoin(DocumentProfile, DocumentProfile.document_id == Document.id)
        .where(
            WisdomProfileAnchor.node_id.in_(node_ids),
            WisdomProfileAnchor.source_revision == Document.wisdom_source_revision,
            Document.user_id == uid,
            Document.superseded_by.is_(None),
        )
    ):
        anchors[row[0].node_id].append(row)
    return points, skills, anchors


def evidence_rows(db, user_id, skill_ids):
    checks, events = defaultdict(list), defaultdict(list)
    if not skill_ids:
        return checks, events
    for check in db.scalars(
        select(WisdomMicroCheck)
        .where(
            WisdomMicroCheck.user_id == user_id,
            WisdomMicroCheck.direct_subskill_id.in_(skill_ids),
            WisdomMicroCheck.status.in_(("submitted", "assisted")),
        )
        .order_by(WisdomMicroCheck.created_at.asc())
    ):
        checks[check.direct_subskill_id].append(check)
    by_question = defaultdict(set)
    for qid, sid in db.execute(
        select(WisdomQuestionSkill.question_id, WisdomQuestionSkill.sub_skill_id).where(
            WisdomQuestionSkill.sub_skill_id.in_(skill_ids),
            WisdomQuestionSkill.attribution == "direct",
        )
    ):
        by_question[qid].add(sid)
    if by_question:
        for ev in db.scalars(
            select(KnowledgeEvidence)
            .where(
                KnowledgeEvidence.user_id == user_id,
                KnowledgeEvidence.question_id.in_(by_question.keys()),
                KnowledgeEvidence.source.in_(("quiz", "photo", "review")),
                KnowledgeEvidence.correct.is_not(None),
                KnowledgeEvidence.independent.is_(True),
            )
            .order_by(KnowledgeEvidence.created_at.asc())
        ):
            for sid in by_question[ev.question_id]:
                events[sid].append(ev)
    return checks, events
