"""Read-only metadata shared by today's quick review and review submissions."""
from sqlalchemy import func, select

from ...models import Chunk, Document, KnowledgeEvidence, MistakeState
from ...models.curation_models import active_chunk
from ..agent.ai_contract import safe_error_code
from ..knowledge.knowledge import points_for_question


def public_options(options):
    return [{"key": str(option["key"]), "text": str(option["text"])} for option in (options or [])
            if isinstance(option, dict) and "key" in option and "text" in option]


def located_source(db, question, document_id=None):
    source_id = question.source_document_id or document_id
    quote = (question.source_quote or "").strip()
    if not source_id or not quote:
        return None, None
    source = db.execute(select(Document.id, Chunk.locator).join(
        Chunk, Chunk.document_id == Document.id,
    ).where(
        Document.id == source_id, Document.user_id == question.user_id,
        Document.status.not_in({"deleted", "archived", "disabled", "failed"}),
        Document.superseded_by.is_(None), Chunk.user_id == question.user_id,
        active_chunk(), func.length(func.trim(Chunk.locator)) > 0, func.instr(Chunk.text, quote) > 0,
    ).order_by(Chunk.ordinal, Chunk.id).limit(1)).first()
    return tuple(source) if source is not None else (None, None)


def previous_error_cause(db, question):
    row = db.execute(select(MistakeState.cause, MistakeState.error_tag).where(
        MistakeState.item_key == f"question:{question.id}", MistakeState.user_id == question.user_id,
        MistakeState.question_id == question.id, MistakeState.corrected_at.is_not(None),
    )).first()
    if row is None:
        return None
    known_tags = {"concept": "concept", "reading": "condition", "method": "method", "calculation": "calculation"}
    category = known_tags.get(row.error_tag) or safe_error_code(row.cause)
    return None if category == "unknown" else category


def review_metadata(db, question, *, point=None, points=None, document_id=None):
    if points is None:
        points = points_for_question(db, question)
    if point is None and points:
        point = points[0]
    source_id, source_locator = located_source(db, question, document_id)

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
