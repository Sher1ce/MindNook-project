"""shared：S1 对话内嵌单步微检验生命周期（严格绑定校验、稳定 family_id、条件原子状态转换与本地判分）。"""
from __future__ import annotations

from datetime import timedelta
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models import ChatSession, KnowledgeEvidence, KnowledgePoint, now
from ...models.wisdom_models import (
    WisdomMicroCheck, WisdomNode, WisdomNodePoint,
    WisdomNodeSkill, WisdomPolicyLog, WisdomSubskill,
)
from ...schemas.wisdom_schemas import WisdomMicroCheckPublicOut, to_public_micro_check
from ..teaching import exam_guard, exam_mode
from ..knowledge.knowledge_evidence import record_chat_micro_evidence
from .wisdom_grader import grade_micro_check
from .wisdom_observations import record_observation
from .wisdom_scoring import determine_subskill_status
from .wisdom_spine import collect_subskill_evidences, has_verifiable_contract, rebuild_subject_spine

__all__ = ["issue_micro_check", "submit_micro_check", "request_micro_check_hint", "skip_micro_check"]

MICRO_CHECK_TTL_MINUTES = 30


def _ensure_session(db: Session, user_id: str, session_id: str | None) -> ChatSession:
    if session_id:
        existing = db.get(ChatSession, session_id)
        if existing is not None:
            if existing.user_id != user_id:
                raise HTTPException(404, "未找到指定会话")
            return existing
    latest = db.scalar(select(ChatSession).where(ChatSession.user_id == user_id).order_by(ChatSession.updated_at.desc()).limit(1))
    if latest is not None and not session_id:
        return latest
    created = ChatSession(id=session_id if (session_id and len(session_id) <= 36) else None, user_id=user_id, title="智慧库微检验会话", document_ids=[])
    db.add(created)
    db.flush()
    return created


def _owned_check(db: Session, user_id: str, check_id: str) -> WisdomMicroCheck:
    row = db.get(WisdomMicroCheck, check_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "未找到指定微检验记录")
    return row


def lock_check_write(db: Session):
    stamp = exam_mode.lock(db)
    exam_guard.guard_active(db)
    return stamp


def issue_micro_check(
    db: Session,
    user_id: str | None,
    *,
    session_id: str | None = None,
    subject_id: str | None = None,
    wisdom_node_id: str | None = None,
    sub_skill_id: str | None = None,
    knowledge_point_id: str | None = None,
    prompt_hint: str | None = None,
    family_id: str | None = None,
    allow_none: bool = False,
    reuse_diagnosis: bool = False,
    diagnosis_contract: dict | None = None,
) -> WisdomMicroCheckPublicOut | None:
    """严格核验 subject/node/subskill/kp 归属绑定，冻结稳定 family_id 与判分契约；无合格模板时返回 None 或 422。"""
    if diagnosis_contract is None:
        exam_guard.guard(db)
    uid = user_id or current_user_id()
    chat_session = _ensure_session(db, uid, session_id)
    if reuse_diagnosis:
        from .wisdom_diagnosis import get_active_diagnosis

        active = get_active_diagnosis(db, uid, chat_session.id)
        if active is not None:
            return active.active_check

    skill: WisdomSubskill | None = None
    node: WisdomNode | None = None
    kp: KnowledgePoint | None = None

    if sub_skill_id:
        skill = db.get(WisdomSubskill, sub_skill_id)
        if skill is None or skill.user_id != uid:
            raise HTTPException(404, "未找到指定子技能")
    if wisdom_node_id:
        node = db.get(WisdomNode, wisdom_node_id)
        if node is None or node.user_id != uid:
            raise HTTPException(404, "未找到指定主干节点")
    if knowledge_point_id:
        kp = db.get(KnowledgePoint, knowledge_point_id)
        if kp is None or kp.user_id != uid:
            raise HTTPException(404, "未找到指定知识点")

    resolved_subject_id = (
        subject_id
        or (node.subject_id if node else None)
        or (skill.subject_id if skill else None)
        or (kp.subject_id if kp else None)
    )
    if subject_id and node and node.subject_id != subject_id:
        raise HTTPException(422, "主干节点与指定学科不匹配")
    if subject_id and skill and skill.subject_id != subject_id:
        raise HTTPException(422, "子技能与指定学科不匹配")
    if resolved_subject_id and kp and kp.subject_id and kp.subject_id != resolved_subject_id:
        raise HTTPException(422, "知识点与指定学科不匹配")
    if node and skill:
        bound = db.scalar(select(WisdomNodeSkill).where(WisdomNodeSkill.node_id == node.id, WisdomNodeSkill.sub_skill_id == skill.id))
        if bound is None:
            raise HTTPException(422, "子技能未绑定到指定主干节点")
    if node and kp:
        node_pts = list(db.scalars(select(WisdomNodePoint.point_id).where(WisdomNodePoint.node_id == node.id)))
        if node_pts and kp.id not in set(node_pts):
            raise HTTPException(422, "知识点未绑定到指定主干节点")

    if skill is None and node is not None:
        skill = db.scalar(select(WisdomSubskill).join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id).where(WisdomNodeSkill.node_id == node.id).limit(1))
    if skill is None and resolved_subject_id:
        skills = list(db.scalars(select(WisdomSubskill).where(WisdomSubskill.user_id == uid, WisdomSubskill.subject_id == resolved_subject_id).order_by(WisdomSubskill.updated_at.desc())))
        if not skills:
            rebuild_subject_spine(db, uid, resolved_subject_id)
            skills = list(db.scalars(select(WisdomSubskill).where(WisdomSubskill.user_id == uid, WisdomSubskill.subject_id == resolved_subject_id)))
        if prompt_hint and skills:
            hint_low = prompt_hint.lower()
            skill = next((s for s in skills if any(t in hint_low for t in (s.title.lower(), s.condition_desc.lower()) if t)), skills[0])
        elif skills:
            skill = skills[0]

    if node is None and skill is not None:
        node = db.scalar(select(WisdomNode).join(WisdomNodeSkill, WisdomNodeSkill.node_id == WisdomNode.id).where(WisdomNodeSkill.sub_skill_id == skill.id).limit(1))

    resolved_kp_id = kp.id if kp else None
    if resolved_kp_id is None and node is not None:
        resolved_kp_id = db.scalar(select(WisdomNodePoint.point_id).where(WisdomNodePoint.node_id == node.id).order_by(WisdomNodePoint.order_index.asc()).limit(1))
    if resolved_kp_id is None and resolved_subject_id:
        resolved_kp_id = db.scalar(select(KnowledgePoint.id).where(KnowledgePoint.user_id == uid, KnowledgePoint.subject_id == resolved_subject_id).order_by(KnowledgePoint.importance.desc()).limit(1))

    raw_contract = dict(diagnosis_contract or (skill.grading_contract_json if skill else None) or {})
    raw_contract.pop("_diagnosis", None)
    raw_contract.pop("diagnosis_variants", None)
    if not has_verifiable_contract(raw_contract):
        if allow_none:
            return None
        raise HTTPException(422, "当前专题或子技能尚无已验证的可判分微检验契约")

    ckind = str(raw_contract.get("kind") or raw_contract.get("type") or "expr_equiv")
    raw_contract["kind"] = ckind
    raw_contract["type"] = ckind

    norm_sigs: list[dict[str, Any]] = []
    for sig in raw_contract.get("error_signatures") or (skill.error_signatures_json if skill else ()) or ():
        if isinstance(sig, dict):
            code = str(sig.get("signature") or sig.get("code") or "common_error")
            expr = sig.get("expr") or sig.get("pattern")
            entry = {**sig, "signature": code, "code": code}
            if expr and "expr" not in entry:
                entry["expr"] = expr
            norm_sigs.append(entry)
    raw_contract["error_signatures"] = norm_sigs
    if ckind == "expr_equiv" and not raw_contract.get("target") and raw_contract.get("expected_expr"):
        raw_contract["target"] = raw_contract["expected_expr"]
    if ckind == "numeric_unit" and not raw_contract.get("expected_unit") and raw_contract.get("unit"):
        raw_contract["expected_unit"] = raw_contract["unit"]
    if ckind == "material_exact" and not raw_contract.get("accepted_answers") and raw_contract.get("accepted_terms"):
        raw_contract["accepted_answers"] = raw_contract["accepted_terms"]

    focus_title = skill.title if skill else (node.title if node else "关键步骤")
    public_prompt = str(raw_contract.get("public_prompt") or f"【单步微检验·{focus_title}】请写出当前关键一步的目标表达式：")
    tpl_key = str(raw_contract.get("template_key") or raw_contract.get("family_id") or ckind)
    stable_family_id = (family_id.strip() if (family_id and family_id.strip()) else f"tpl:{skill.id if skill else 'node'}:{tpl_key}")[:120]

    stamp = now()
    row = WisdomMicroCheck(
        user_id=uid, session_id=chat_session.id, knowledge_point_id=resolved_kp_id,
        direct_subskill_id=skill.id if skill else None, family_id=stable_family_id,
        prompt_version="v1", public_prompt=public_prompt,
        private_grading_contract_json=raw_contract, status="issued",
        expires_at=stamp + timedelta(minutes=MICRO_CHECK_TTL_MINUTES), created_at=stamp,
    )
    db.add(row)
    db.flush()
    if diagnosis_contract is None and row.direct_subskill_id:
        from .wisdom_diagnosis import bind_counterexample

        bind_counterexample(db, row, template_family=f"tpl:{skill.id}:{tpl_key}"[:120])
    return to_public_micro_check(row)


def _next_action_for(outcome: str, subskill_status: str, is_assisted: bool) -> str:
    if outcome == "pass":
        return "MICRO_VERIFY" if is_assisted else "DIRECT_EXPLAIN"
    if outcome == "signature_error":
        return "CONTRAST_DRILL" if subskill_status == "blind_spot" else "SCAFFOLD_HINT"
    if outcome == "other_wrong":
        return "SCAFFOLD_HINT"
    return "DIRECT_EXPLAIN"


def _replay_result(db: Session, uid: str, row: WisdomMicroCheck) -> dict[str, Any]:
    evs = collect_subskill_evidences(db, uid, row.direct_subskill_id) if row.direct_subskill_id else []
    st = determine_subskill_status(evs) if row.direct_subskill_id else ("local_pass" if row.outcome == "pass" else "fragile")
    ev_row = (
        db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == uid, KnowledgeEvidence.knowledge_point_id == row.knowledge_point_id,
            KnowledgeEvidence.dedupe_key == f"chat_micro:{row.check_id}",
        ))
        if row.knowledge_point_id else None
    )
    return {
        "check_id": row.check_id, "status": row.status, "outcome": row.outcome or "abstain",
        "matched_signature": row.matched_signature, "reason_code": "idempotent_replay",
        "feedback": "已返回该微检验的首次有效判分结果（幂等防重，不重复计分）。",
        "subskill_status": st, "next_action": _next_action_for(row.outcome or "abstain", st, row.status == "assisted"),
        "idempotent_replay": True, "evidence_id": ev_row.id if ev_row else None,
        "was_assisted": row.status == "assisted",
    }


def submit_micro_check(
    db: Session,
    user_id: str | None,
    check_id: str,
    *,
    raw_answer: str,
    idempotency_key: str,
    used_hint: bool = False,
    self_reported_guess: bool = False,
) -> dict[str, Any]:
    """Grade against the frozen contract before taking the write reservation."""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    row = _owned_check(db, uid, check_id)
    clean_idem = (idempotency_key or "").strip()[:160]
    if not clean_idem:
        raise HTTPException(422, "idempotency_key 不可为空")

    if row.status in ("submitted", "assisted") and row.outcome is not None:
        return _replay_result(db, uid, row)

    grade_res = None
    if row.outcome is None and row.expires_at > now():
        grade_res = grade_micro_check(row.private_grading_contract_json, raw_answer)

    stamp = lock_check_write(db)
    row = _owned_check(db, uid, check_id)
    if row.status == "skipped":
        raise HTTPException(409, "该微检验已跳过，无法继续提交")
    if row.status == "expired" or (row.outcome is None and row.expires_at <= stamp):
        row.status, row.outcome = "expired", "abstain"
        return {
            "check_id": row.check_id, "status": "expired", "outcome": "abstain",
            "matched_signature": None, "reason_code": "check_expired",
            "feedback": "该微检验已过有效期，已安全弃判。", "subskill_status": "unobserved",
            "next_action": "DIRECT_EXPLAIN", "idempotent_replay": False, "evidence_id": None,
            "was_assisted": False,
        }
    if row.outcome is not None:
        return _replay_result(db, uid, row)

    from .wisdom_diagnosis import advance_diagnosis_on_check_submit, diagnosis_for_check

    diagnosis = diagnosis_for_check(db, row, stamp)
    was_assisted = (row.status == "assisted") or bool(used_hint)
    if grade_res is None:
        raise HTTPException(409, "该微检验状态已变化，请刷新后重试")
    row.answer_payload = json.dumps(
        {"raw_answer": (raw_answer or "")[:800], "used_hint": was_assisted, "self_reported_guess": bool(self_reported_guess)},
        ensure_ascii=False,
    )
    final_status = "assisted" if was_assisted else "submitted"
    row.status = final_status
    row.outcome = grade_res.outcome
    row.matched_signature = grade_res.matched_signature
    row.idempotency_key = clean_idem
    row.submitted_at = stamp
    evidence_id: str | None = None
    if row.knowledge_point_id and grade_res.outcome != "abstain":
        is_correct = grade_res.outcome == "pass"
        is_indep = bool(is_correct and not was_assisted and not self_reported_guess)
        ev = record_chat_micro_evidence(
            db, row.knowledge_point_id, check_id=row.check_id, correct=is_correct,
            independent=is_indep, used_hint=was_assisted, used_answer=False,
            session_id=row.session_id, direct_subskill_id=row.direct_subskill_id,
            family_id=row.family_id, outcome=grade_res.outcome,
            matched_signature=grade_res.matched_signature, idempotency_key=clean_idem,
            created_at=stamp, detail={"reason_code": grade_res.reason_code, "assisted": was_assisted, "self_reported_guess": bool(self_reported_guess)},
        )
        evidence_id = ev.id

    record_observation(
        db, uid, origin_key=f"micro_check:{row.check_id}",
        focus_key=f"subskill:{row.direct_subskill_id or row.check_id}",
        origin_kind="micro_check", evidence_id=evidence_id,
        verification="verified" if grade_res.outcome in ("pass", "signature_error") else "unverified",
        detail_json={"outcome": grade_res.outcome, "matched_signature": grade_res.matched_signature},
    )
    if row.direct_subskill_id and not was_assisted and not self_reported_guess and grade_res.outcome != "abstain":
        prior_log = db.scalar(
            select(WisdomPolicyLog)
            .where(
                WisdomPolicyLog.user_id == uid,
                WisdomPolicyLog.sub_skill_id == row.direct_subskill_id,
                WisdomPolicyLog.family_id != (row.family_id or ""),
                WisdomPolicyLog.followup_outcome.is_(None),
            )
            .order_by(WisdomPolicyLog.created_at.desc())
            .limit(1)
        )
        if prior_log is not None:
            prior_log.followup_outcome = grade_res.outcome
            prior_log.next_unprompted_new_family_pass = grade_res.outcome == "pass"

    db.add(WisdomPolicyLog(
        user_id=uid, session_id=row.session_id, sub_skill_id=row.direct_subskill_id,
        action="MICRO_VERIFY", difficulty="medium", family_id=row.family_id,
        assisted=was_assisted, followup_outcome=None,
        next_unprompted_new_family_pass=None,
        created_at=stamp,
    ))
    db.flush()

    diag_out = advance_diagnosis_on_check_submit(
        db,
        diagnosis,
        row,
        is_guess=bool(self_reported_guess),
        stamp=stamp,
    )

    if row.direct_subskill_id:
        evs = collect_subskill_evidences(db, uid, row.direct_subskill_id)
        subskill_status = determine_subskill_status(evs)
    else:
        subskill_status = "local_pass" if (grade_res.outcome == "pass" and not was_assisted and not self_reported_guess) else "fragile"

    next_action = _next_action_for(grade_res.outcome, subskill_status, was_assisted)
    return {
        "check_id": row.check_id, "status": final_status, "outcome": grade_res.outcome,
        "matched_signature": grade_res.matched_signature, "reason_code": grade_res.reason_code,
        "feedback": grade_res.detail_safe, "subskill_status": subskill_status,
        "next_action": next_action, "idempotent_replay": False, "evidence_id": evidence_id,
        "was_assisted": was_assisted,
        "diagnosis_phase": diag_out.phase if diag_out is not None else None,
        "locked_root_cause": diag_out.locked_root_cause if diag_out is not None else None,
        "next_check": diag_out.active_check if diag_out is not None else None,
    }


def request_micro_check_hint(db: Session, user_id: str | None, check_id: str) -> dict[str, Any]:
    """条件更新将待答微检验标为 assisted 并返回 1 条防泄题脚手架提示。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    stamp = lock_check_write(db)
    row = _owned_check(db, uid, check_id)
    if row.status not in ("issued", "assisted") or row.outcome is not None or row.expires_at <= stamp:
        raise HTTPException(409, "该微检验已结束，无法申请提示")
    from .wisdom_diagnosis import diagnosis_for_check

    diagnosis_for_check(db, row, stamp)
    if row.status == "issued":
        row.status = "assisted"
        db.add(WisdomPolicyLog(user_id=uid, session_id=row.session_id, sub_skill_id=row.direct_subskill_id, action="SCAFFOLD_HINT", difficulty="medium", family_id=row.family_id, assisted=True))
    contract = row.private_grading_contract_json or {}
    hint = str(contract.get("hint") or "请先检查当前步骤的核心恒等变形条件，关注指数、符号与系数是否完整保留。")
    db.flush()
    return {"check_id": row.check_id, "hint": hint, "assisted": True}


def skip_micro_check(db: Session, user_id: str | None, check_id: str) -> dict[str, Any]:
    """条件原子更新将待答微检验标为终态 skipped 并切换主动作至 DIRECT_EXPLAIN。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    stamp = lock_check_write(db)
    row = _owned_check(db, uid, check_id)
    if row.status == "skipped":
        return {"check_id": row.check_id, "status": "skipped", "next_action": "DIRECT_EXPLAIN"}
    claim = db.execute(
        update(WisdomMicroCheck)
        .where(
            WisdomMicroCheck.check_id == row.check_id,
            WisdomMicroCheck.user_id == uid,
            WisdomMicroCheck.status.in_(("issued", "assisted")),
            WisdomMicroCheck.outcome.is_(None),
            WisdomMicroCheck.expires_at > stamp,
        )
        .values(status="skipped", outcome="abstain")
    )
    if claim.rowcount != 1:
        raise HTTPException(409, "该微检验已结束，无法跳过")
    from ...models.wisdom_models import WisdomDiagnosis

    active_diag = db.scalar(
        select(WisdomDiagnosis).where(
            WisdomDiagnosis.user_id == uid,
            WisdomDiagnosis.session_id == row.session_id,
            WisdomDiagnosis.phase != "closure",
            WisdomDiagnosis.active_check_id == row.check_id,
        )
    )
    if active_diag is not None:
        db.execute(
            update(WisdomDiagnosis)
            .where(
                WisdomDiagnosis.id == active_diag.id,
                WisdomDiagnosis.user_id == uid,
                WisdomDiagnosis.version == active_diag.version,
                WisdomDiagnosis.active_check_id == row.check_id,
            )
            .values(active_check_id=None, version=WisdomDiagnosis.version + 1, updated_at=stamp)
        )
    db.flush()
    return {"check_id": row.check_id, "status": "skipped", "next_action": "DIRECT_EXPLAIN"}
