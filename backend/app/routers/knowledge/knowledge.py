from typing import Literal
from datetime import timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Document, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion, Question
from ...schemas import (KnowledgeEvidenceOut, KnowledgeExplainIn, KnowledgeRecomputeIn,
    KnowledgeLearningPathOut, KnowledgePathRecommendation, KnowledgePointDetail,
    KnowledgePointIn, KnowledgePointOut, KnowledgePointPatch,
    KnowledgePrerequisiteIn, KnowledgePrerequisiteOut, OK, UnderstandingStatus)
from ...services.knowledge import knowledge_path, knowledge_prerequisites
from ...services.platform.auth_context import current_user_id
from ...services.knowledge.knowledge_evidence import (
    add_evidence,
    evidence_for_points,
    recompute_all,
    recompute_understanding,
    sanitize_evidence_detail,
    unique_evidence,
)
import hashlib
import json
from ...services.materials.documents import owned, validate_subject
from ...services.knowledge.mastery_policy import level_index
from ...services.knowledge.knowledge import (
    delete_points, grouped_points_out, merge_points, normalized_name, point_detail, point_groups,
    point_out, similar_names, upsert_points,
)
from ...schemas.knowledge import KnowledgePointDeleteIn, ManagedKnowledgePoint

router = APIRouter(prefix="/knowledge-points", tags=["知识点"])


@router.get("", response_model=list[ManagedKnowledgePoint])
def list_points(subject_id: str | None = None, q: str = "", chapter_id: str | None = None,
                sort: Literal["mastery", "importance", "recent"] = "mastery",
                understanding_status: UnderstandingStatus | None = None,
                status: UnderstandingStatus | None = None,
                limit: int = Query(100, ge=1, le=500),
                offset: int = Query(0, ge=0),
                db: Session = Depends(get_db)):
    query = select(KnowledgePoint).where(KnowledgePoint.user_id == current_user_id())
    if subject_id is not None:
        query = query.where(KnowledgePoint.subject_id == (None if subject_id == "none" else subject_id))
    if chapter_id is not None:
        user_id = current_user_id()
        documents = select(KnowledgePointDocument.knowledge_point_id).join(
            Document, Document.id == KnowledgePointDocument.document_id,
        ).where(Document.user_id == user_id, Document.chapter_id.is_not(None))
        questions = select(KnowledgePointQuestion.knowledge_point_id).join(
            Question, Question.id == KnowledgePointQuestion.question_id,
        ).outerjoin(Document, (Document.id == Question.source_document_id) & (Document.user_id == user_id))
        inferred = func.coalesce(Question.chapter_id, Document.chapter_id)
        questions = questions.where(Question.user_id == user_id, inferred.is_not(None))
        if chapter_id != "none":
            documents = documents.where(Document.chapter_id == chapter_id)
            questions = questions.where(inferred == chapter_id)
        matches = KnowledgePoint.id.in_(documents.union(questions))
        query = query.where(~matches if chapter_id == "none" else matches)
    if q:
        query = query.where(func.instr(func.casefold(
            KnowledgePoint.name + KnowledgePoint.summary + KnowledgePoint.detail,
        ), q.casefold()) > 0)
    matches = KnowledgePoint.id.in_(query.with_only_columns(KnowledgePoint.id).correlate(None))
    candidates = db.execute(select(KnowledgePoint, matches).where(
        KnowledgePoint.user_id == current_user_id(),
    )).all()
    matching_ids = {point.id for point, matched in candidates if matched}
    points = [point for point, _ in candidates]
    groups = [group for group in point_groups(points) if any(point.id in matching_ids for point in group)]
    rows = grouped_points_out(db, groups)
    if understanding_status is not None or status is not None:
        rows = [row for row in rows if row.understanding_status == (status or understanding_status)]
    rows.sort(key=lambda point: (point.created_at, point.id))
    # Keep the legacy sort parameter, but use authoritative six-level progress.
    rows.sort(key=lambda point: level_index(point) if sort == "mastery" else
              getattr(point, {"recent": "last_activity_at"}.get(sort, sort)),
              reverse=sort != "mastery")
    return rows[offset:offset + limit]


@router.post("/batch-delete", response_model=OK)
def batch_delete_points(body: KnowledgePointDeleteIn, db: Session = Depends(get_db)):
    delete_points(db, current_user_id(), body.ids)
    db.commit()
    return OK()


@router.post("/recompute")
def recompute_points(db: Session = Depends(get_db)):
    result = recompute_all(db, current_user_id())
    db.commit()
    return result


@router.get("/prerequisites", response_model=list[KnowledgePrerequisiteOut])
def list_all_point_prerequisites(db: Session = Depends(get_db)):
    return knowledge_prerequisites.list_all_prerequisites(db, current_user_id())


@router.get("/learning-paths/recommended", response_model=list[KnowledgePathRecommendation])
def recommended_learning_paths(
    subject_id: str | None = None, limit: int = Query(5, ge=1, le=50),
    db: Session = Depends(get_db),
):
    return knowledge_path.recommended_learning_paths(
        db, current_user_id(), subject_id=subject_id, limit=limit,
    )


@router.get("/{point_id}", response_model=KnowledgePointDetail)
def get_point(point_id: str, db: Session = Depends(get_db)):
    return point_detail(db, owned(db, KnowledgePoint, point_id))


@router.get("/{point_id}/learning-path", response_model=KnowledgeLearningPathOut)
def get_learning_path(
    point_id: str, include_mastered: bool = False, max_depth: int = Query(10, ge=1, le=30),
    db: Session = Depends(get_db),
):
    return knowledge_path.learning_path(
        db, current_user_id(), point_id,
        include_mastered=include_mastered, max_depth=max_depth,
    )


@router.get("/{point_id}/prerequisites", response_model=list[KnowledgePrerequisiteOut])
def list_point_prerequisites(point_id: str, db: Session = Depends(get_db)):
    return knowledge_prerequisites.list_prerequisites(db, point_id, current_user_id())


@router.post("/{point_id}/prerequisites", response_model=KnowledgePrerequisiteOut)
def add_point_prerequisite(
    point_id: str, body: KnowledgePrerequisiteIn, db: Session = Depends(get_db),
):
    edge = knowledge_prerequisites.add_prerequisite(
        db, point_id, body.prerequisite_id, current_user_id(),
    )
    db.commit()
    return edge


@router.delete("/{point_id}/prerequisites", response_model=OK)
def delete_point_prerequisite(
    point_id: str, prerequisite_id: str = Query(min_length=1, max_length=36),
    db: Session = Depends(get_db),
):
    knowledge_prerequisites.remove_prerequisite(
        db, point_id, prerequisite_id, current_user_id(),
    )
    db.commit()
    return OK()


@router.get("/{point_id}/evidence", response_model=list[KnowledgeEvidenceOut])
def get_evidence(point_id: str, db: Session = Depends(get_db)):
    point = owned(db, KnowledgePoint, point_id)
    candidates = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == point.user_id, KnowledgePoint.subject_id == point.subject_id)).all()
    group = next(group for group in point_groups(candidates) if point in group)
    rows = list(reversed(unique_evidence(evidence_for_points(db, group))))
    questions = {q.id: q.stem for q in db.scalars(select(Question).where(
        Question.id.in_({r.question_id for r in rows if r.question_id}),
        Question.user_id == current_user_id()))}
    return [KnowledgeEvidenceOut.model_validate(row).model_copy(update={
        "detail": sanitize_evidence_detail(row.detail),
        "question_summary": questions.get(row.question_id) or (row.detail or {}).get("question_summary")
    }) for row in rows]


@router.post("/{point_id}/recompute")
def recompute_point(point_id: str, body: KnowledgeRecomputeIn | None = None, db: Session = Depends(get_db)):
    point = owned(db, KnowledgePoint, point_id)
    result = recompute_understanding(db, point, requested_status=body.requested_status if body else None)
    db.commit()
    view = point_detail(db, point)
    return {"knowledge_point_id": point.id, **result, "display": {
        "understanding_status": view.understanding_status, "evidence_count": view.evidence_count,
        "calibrated": view.calibrated}}


@router.post("/{point_id}/explain")
def explain_point(point_id: str, body: KnowledgeExplainIn, db: Session = Depends(get_db)):
    point = owned(db, KnowledgePoint, point_id)
    data = body.model_dump()
    key = "explain:" + hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    row = add_evidence(db, point, source="explain", dedupe_key=key, independent=False,
        detail={**data, "origin_table": "knowledge_explain", "semantic_verification": "pending"})
    if point.explained_at is None or point.explained_at < row.created_at:
        point.explained_at = row.created_at
        db.flush()
    result = recompute_understanding(db, point)
    db.commit()
    view = point_detail(db, point)
    explained_at = point.explained_at
    if explained_at.tzinfo is None:
        explained_at = explained_at.replace(tzinfo=timezone.utc)
    return {"knowledge_point_id": point.id, "evidence_id": row.id,
            "explained_at": explained_at.isoformat(), **result, "display": {
                "understanding_status": view.understanding_status, "evidence_count": view.evidence_count,
                "calibrated": view.calibrated}}


@router.post("", response_model=KnowledgePointOut)
def create_point(body: KnowledgePointIn, db: Session = Depends(get_db)):
    validate_subject(db, body.subject_id)
    points = upsert_points(db, current_user_id(), body.subject_id, None, [body.model_dump()])
    db.commit()
    return point_out(db, points[0])


@router.patch("/{point_id}", response_model=KnowledgePointOut)
def patch_point(point_id: str, body: KnowledgePointPatch, db: Session = Depends(get_db)):
    kp = owned(db, KnowledgePoint, point_id)
    values = body.model_dump(exclude_unset=True)
    if any(value is None for key, value in values.items() if key != "subject_id"):
        raise HTTPException(422, "知识点字段不能为空")
    if "subject_id" in values:
        validate_subject(db, values["subject_id"])
    requested_status = values.pop("understanding_status", None)
    name = values.get("name", kp.name).strip()
    if not normalized_name(name):
        raise HTTPException(422, "知识点名称不能为空或只有标点")
    subject_id = values.get("subject_id", kp.subject_id)
    candidates = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == kp.user_id, KnowledgePoint.subject_id == subject_id,
        KnowledgePoint.id != kp.id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    duplicate = next((item for item in candidates if similar_names(item.name, name)), None)
    for field, value in values.items():
        if duplicate is not None:
            if field in {"summary", "detail"} and len(value) <= len(getattr(kp, field)):
                continue
            if field == "importance":
                value = max(kp.importance, value)
        setattr(kp, field, value.strip() if field == "name" else value)
    if duplicate is not None:
        kp = merge_points(db, kp, duplicate)
    if requested_status is not None:
        db.flush()
        recompute_understanding(db, kp, requested_status=requested_status)
    db.commit()
    return point_out(db, kp)


@router.delete("/{point_id}", response_model=OK)
def delete_point(point_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, KnowledgePoint, point_id))
    db.commit()
    return OK()
