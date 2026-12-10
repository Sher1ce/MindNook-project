"""Read-only metadata shared by today's quick review and review submissions."""
from sqlalchemy import func, select

from ...models import Chunk, Document, KnowledgeEvidence
from ..knowledge.knowledge import points_for_question


def review_metadata(db, question, *, point=None, points=None, document_id=None):
    if points is None:
        points = points_for_question(db, question)
    if point is None and points:
        point = points[0]
    source_id = question.source_document_id or document_id
    source_locator = None
    if source_id:
        quote = (question.source_quote or "").strip()
        locator = select(Chunk.locator).where(
            Chunk.document_id == Document.id, Chunk.user_id == question.user_id,
            Chunk.locator.is_not(None), Chunk.locator != "", func.instr(Chunk.text, quote) > 0,
        ).order_by(Chunk.ordinal, Chunk.id).limit(1).scalar_subquery() if quote else None
        source = db.execute(select(Document.id, locator).where(
            Document.id == source_id, Document.user_id == question.user_id,
        )).first()
        source_id, source_locator = source if source is not None else (None, None)

    independent_count = 0
    if points:
        evidence = KnowledgeEvidence
        # An attempt can be linked to multiple points, but is counted only once.
        independent_count = db.scalar(select(func.count(func.distinct(func.coalesce(
            evidence.dedupe_key, evidence.id,
        )))).where(
            evidence.user_id == question.user_id, evidence.question_id == question.id,
            evidence.knowledge_point_id.in_([kp.id for kp in points]), evidence.source == "review",
            evidence.correct.is_(True), evidence.independent.is_(True),
            evidence.used_hint.is_(False), evidence.used_answer.is_(False),
        ))
    return dict(knowledge_point_id=point.id if point else None,
                knowledge_point_name=point.name if point else None,
                source_document_id=source_id, source_locator=source_locator,
                independent_count=independent_count)
