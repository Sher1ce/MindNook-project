"""知域：S1 智慧库（Wisdom Hub）路由：全景脉络、主干重建、资料用途备注、单步微检验与路由预览。"""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session

from ...db import get_db
from ...services.materials import document_profiles
from ...services.teaching import exam_guard
from ...services.wisdom import wisdom_clustering, wisdom_diagnosis, wisdom_links, wisdom_micro_checks, wisdom_router, wisdom_spine
from ...schemas.wisdom_schemas import (
    DocumentProfileOut,
    DocumentRole,
    DocumentStage,
    IntentSource,
    StrictModel,
    WisdomClusterRunOut,
    WisdomDiagnosisExitOut,
    WisdomDiagnosisOut,
    WisdomDiagnosisStartIn,
    WisdomLinkOut,
    WisdomLinksRecomputeOut,
    WisdomLinkStatus,
    WisdomMicroCheckHintOut,
    WisdomMicroCheckPublicOut,
    WisdomMicroCheckResultOut,
    WisdomMicroCheckSkipOut,
    WisdomRoutePreviewOut,
    WisdomSubskillMergeRevertOut,
)
from ...services.platform.auth_context import current_user_id

router = APIRouter(prefix="/wisdom", tags=["智慧库"])


class DocumentProfilePutIn(StrictModel):
    user_note: str = Field(default="", max_length=2000)
    role: DocumentRole | None = None
    stage: DocumentStage | None = None
    intent_source: IntentSource = "user_note"
    expected_revision: int | None = Field(default=None, ge=0)


class MicroCheckIssueBody(StrictModel):
    session_id: str | None = Field(default=None, max_length=36)
    subject_id: str | None = Field(default=None, max_length=36)
    wisdom_node_id: str | None = Field(default=None, max_length=36)
    sub_skill_id: str | None = Field(default=None, max_length=36)
    knowledge_point_id: str | None = Field(default=None, max_length=36)
    prompt_hint: str | None = Field(default=None, max_length=500)
    family_id: str | None = Field(default=None, max_length=120)


class MicroCheckSubmitBody(StrictModel):
    raw_answer: str = Field(default="", max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=160)
    used_hint: bool = False
    self_reported_guess: bool = False


class RoutePreviewBody(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=36)
    document_ids: list[str] | None = None
    subject_id: str | None = Field(default=None, max_length=36)
    explicit_stuck: bool = False


class BatchDeleteNodesBody(StrictModel):
    node_ids: list[str] = Field(min_length=1, max_length=200)


@router.get("/overview")
def get_overview(
    subject_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_spine.get_wisdom_overview(db, uid, subject_id=subject_id)
    db.commit()
    return result


@router.post("/subjects/{subject_id}/rebuild-spine")
def rebuild_spine(
    subject_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_spine.rebuild_subject_spine(db, uid, subject_id)
    db.commit()
    return result


@router.post("/subjects/{subject_id}/prune-empty")
def prune_empty_nodes(
    subject_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_spine.prune_empty_wisdom_nodes(db, uid, subject_id)
    db.commit()
    return result


@router.delete("/nodes/{node_id}")
def delete_node(
    node_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_spine.delete_wisdom_node(db, uid, node_id)
    db.commit()
    return result


@router.post("/nodes/batch-delete")
def batch_delete_nodes(
    body: BatchDeleteNodesBody,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_spine.batch_delete_wisdom_nodes(db, uid, body.node_ids)
    db.commit()
    return result


@router.get("/documents/{document_id}/profile", response_model=DocumentProfileOut)
def get_doc_profile(
    document_id: str,
    db: Session = Depends(get_db),
) -> DocumentProfileOut:
    uid = current_user_id()
    row = document_profiles.get_document_profile(db, document_id, user_id=uid)
    return DocumentProfileOut.model_validate(row)


@router.put("/documents/{document_id}/profile", response_model=DocumentProfileOut)
def put_doc_profile(
    document_id: str,
    body: DocumentProfilePutIn,
    db: Session = Depends(get_db),
) -> DocumentProfileOut:
    uid = current_user_id()
    row = document_profiles.upsert_document_profile(
        db,
        document_id,
        user_note=body.user_note,
        role=body.role,
        stage=body.stage,
        intent_source=body.intent_source,
        user_id=uid,
        expected_revision=body.expected_revision,
    )
    db.commit()
    return DocumentProfileOut.model_validate(row)


@router.post("/micro-checks/issue", response_model=WisdomMicroCheckPublicOut)
def issue_check(
    body: MicroCheckIssueBody,
    db: Session = Depends(get_db),
) -> WisdomMicroCheckPublicOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_micro_checks.issue_micro_check(
        db,
        uid,
        session_id=body.session_id,
        subject_id=body.subject_id,
        wisdom_node_id=body.wisdom_node_id,
        sub_skill_id=body.sub_skill_id,
        knowledge_point_id=body.knowledge_point_id,
        prompt_hint=body.prompt_hint,
        family_id=body.family_id,
    )
    if out is None:
        raise HTTPException(422, "当前专题尚未配置可机器验证的微检验契约")
    db.commit()
    return out


@router.post("/micro-checks/{check_id}/submit", response_model=WisdomMicroCheckResultOut)
def submit_check(
    check_id: str,
    body: MicroCheckSubmitBody,
    db: Session = Depends(get_db),
) -> WisdomMicroCheckResultOut:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_micro_checks.submit_micro_check(
        db,
        uid,
        check_id,
        raw_answer=body.raw_answer,
        idempotency_key=body.idempotency_key,
        used_hint=body.used_hint,
        self_reported_guess=body.self_reported_guess,
    )
    db.commit()
    return WisdomMicroCheckResultOut.model_validate(result)


@router.post("/micro-checks/{check_id}/hint", response_model=WisdomMicroCheckHintOut)
def hint_check(
    check_id: str,
    db: Session = Depends(get_db),
) -> WisdomMicroCheckHintOut:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_micro_checks.request_micro_check_hint(db, uid, check_id)
    db.commit()
    return WisdomMicroCheckHintOut.model_validate(result)


@router.post("/micro-checks/{check_id}/skip", response_model=WisdomMicroCheckSkipOut)
def skip_check(
    check_id: str,
    db: Session = Depends(get_db),
) -> WisdomMicroCheckSkipOut:
    exam_guard.guard(db)
    uid = current_user_id()
    result = wisdom_micro_checks.skip_micro_check(db, uid, check_id)
    db.commit()
    return WisdomMicroCheckSkipOut.model_validate(result)


@router.post("/route-preview", response_model=WisdomRoutePreviewOut)
def preview_route(
    body: RoutePreviewBody,
    db: Session = Depends(get_db),
) -> WisdomRoutePreviewOut:
    exam_guard.guard(db)
    uid = current_user_id()
    res = wisdom_router.route_wisdom(
        db,
        uid,
        body.question,
        session_id=body.session_id,
        explicit_doc_ids=body.document_ids,
        subject_id=body.subject_id,
        explicit_stuck=body.explicit_stuck,
    )
    db.commit()
    return WisdomRoutePreviewOut(
        wisdom_active=res.wisdom_active,
        scope_kind=res.scope_kind,
        stage=res.stage,
        subject_id=res.subject_id,
        matched_document_ids=res.matched_document_ids,
        selected_node_ids=res.selected_node_ids,
        action=res.decision.action,
        reason_code=res.decision.reason_code,
        allowed_slots=list(res.decision.allowed_slots),
        max_chars=res.decision.max_chars,
        degraded=res.degraded,
        degraded_reason=res.degraded_reason,
        brief_bytes=res.brief.byte_size,
        brief_tokens=res.brief.estimated_tokens,
    )


@router.get("/links", response_model=list[WisdomLinkOut])
def get_links(
    subject_id: str | None = None,
    node_id: str | None = None,
    status: WisdomLinkStatus | None = None,
    db: Session = Depends(get_db),
) -> list[WisdomLinkOut]:
    exam_guard.guard(db)
    uid = current_user_id()
    return wisdom_links.list_wisdom_links(db, uid, subject_id=subject_id, node_id=node_id, status=status)


@router.post("/subjects/{subject_id}/recompute-links", response_model=WisdomLinksRecomputeOut)
def recompute_links(
    subject_id: str,
    db: Session = Depends(get_db),
) -> WisdomLinksRecomputeOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_links.recompute_subject_links(db, uid, subject_id)
    db.commit()
    return out


@router.get("/diagnoses/active", response_model=WisdomDiagnosisOut | None)
def get_active_diagnosis(
    session_id: str,
    db: Session = Depends(get_db),
) -> WisdomDiagnosisOut | None:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_diagnosis.get_active_diagnosis(db, uid, session_id)
    db.commit()
    return out


@router.post("/diagnoses/start", response_model=WisdomDiagnosisOut)
def start_diagnosis(
    body: WisdomDiagnosisStartIn,
    db: Session = Depends(get_db),
) -> WisdomDiagnosisOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_diagnosis.start_or_resume_diagnosis(db, uid, body)
    db.commit()
    return out


@router.post("/diagnoses/{diagnosis_id}/exit", response_model=WisdomDiagnosisExitOut)
def exit_diagnosis(
    diagnosis_id: str,
    db: Session = Depends(get_db),
) -> WisdomDiagnosisExitOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_diagnosis.exit_diagnosis(db, uid, diagnosis_id)
    db.commit()
    return out


@router.post("/subjects/{subject_id}/cluster-subskills", response_model=WisdomClusterRunOut)
def cluster_subskills(
    subject_id: str,
    db: Session = Depends(get_db),
) -> WisdomClusterRunOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_clustering.run_subskill_clustering_batch(db, uid, subject_id)
    db.commit()
    return out


@router.post("/subskill-merges/{merge_id}/revert", response_model=WisdomSubskillMergeRevertOut)
def revert_subskill_merge(
    merge_id: str,
    db: Session = Depends(get_db),
) -> WisdomSubskillMergeRevertOut:
    exam_guard.guard(db)
    uid = current_user_id()
    out = wisdom_clustering.revert_subskill_merge(db, uid, merge_id)
    db.commit()
    return out
