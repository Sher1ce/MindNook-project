"""知域：S1-B 5 态多轮诊断状态机服务（version CAS 乐观锁、跨重启恢复与反证重开）。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models import ChatSession, Subject, now
from ...models.wisdom_models import (
    WisdomDiagnosis,
    WisdomMicroCheck,
    WisdomNode,
    WisdomNodeSkill,
    WisdomSubskill,
)
from ...schemas.wisdom_schemas import (
    WisdomDiagnosisExitOut,
    WisdomDiagnosisOut,
    WisdomDiagnosisStartIn,
    to_public_micro_check,
)
from ..teaching import exam_guard
from .wisdom_graph_algo import (
    DiagnosisEvent,
    DiagnosisSnapshot,
    advance_diagnosis_state,
    reopen_diagnosis_snapshot,
)
from .wisdom_micro_checks import issue_micro_check, lock_check_write
from .wisdom_spine import diagnosis_seed_variants, has_verifiable_contract, rebuild_subject_spine

__all__ = [
    "DIAGNOSIS_TTL_MINUTES",
    "to_diagnosis_summary",
    "get_active_diagnosis",
    "start_or_resume_diagnosis",
    "advance_diagnosis_on_check_submit",
    "exit_diagnosis",
]

DIAGNOSIS_TTL_MINUTES = 120


def _binding(diag: WisdomDiagnosis, check: WisdomMicroCheck) -> dict:
    return {"id": diag.id, "version": diag.version, "check_id": check.check_id, "family_id": check.family_id,
            "expires_at": check.expires_at.isoformat()}


def _bind(diag: WisdomDiagnosis, check: WisdomMicroCheck) -> None:
    if diag.expires_at:
        check.expires_at = min(check.expires_at, diag.expires_at)
    check.private_grading_contract_json = {**check.private_grading_contract_json,
                                           "_diagnosis": _binding(diag, check)}


def bind_counterexample(db: Session, check: WisdomMicroCheck, *, template_family: str) -> None:
    """Only a card issued for the latest completed, matching diagnosis may reopen it."""
    latest = db.scalar(select(WisdomDiagnosis).where(
        WisdomDiagnosis.user_id == check.user_id, WisdomDiagnosis.session_id == check.session_id,
    ).order_by(WisdomDiagnosis.updated_at.desc(), WisdomDiagnosis.version.desc()).limit(1))
    if (latest and latest.phase == "closure" and latest.sub_skill_id == check.direct_subskill_id
            and latest.closure_status in ("passed_on_spot", "delayed_retest_scheduled", "open_hypothesis")
            and latest.expires_at and latest.expires_at > check.created_at):
        check.family_id = template_family
        _bind(latest, check)


def diagnosis_for_check(db: Session, check: WisdomMicroCheck, stamp: datetime) -> WisdomDiagnosis | None:
    marker = check.private_grading_contract_json.get("_diagnosis")
    if marker is None:
        # Existing databases have a single active pointer and no private marker.
        diag = db.scalar(select(WisdomDiagnosis).where(WisdomDiagnosis.active_check_id == check.check_id))
        if diag is None:
            return None
    else:
        diag = db.get(WisdomDiagnosis, marker["id"])
        if diag is None or marker != _binding(diag, check):
            raise HTTPException(409, "该诊断题已失效，请刷新后重试")
    if (diag.user_id != check.user_id or diag.session_id != check.session_id
            or diag.sub_skill_id != check.direct_subskill_id
            or (diag.expires_at and diag.expires_at <= stamp) or check.expires_at <= stamp):
        raise HTTPException(409, "该诊断题已失效，请刷新后重试")
    if diag.phase != "closure" and diag.active_check_id == check.check_id:
        return diag
    if diag.phase == "closure" and marker is not None and not db.scalar(
        select(WisdomDiagnosis.id).where(
            WisdomDiagnosis.user_id == check.user_id, WisdomDiagnosis.session_id == check.session_id,
            WisdomDiagnosis.id != diag.id, WisdomDiagnosis.started_at >= diag.updated_at,
        ).limit(1)
    ):
        return diag
    raise HTTPException(409, "该诊断题已失效，请刷新后重试")


def _issue_next(db: Session, diag: WisdomDiagnosis) -> str | None:
    if diag.phase == "closure" or diag.sub_skill_id is None:
        return None
    skill = db.get(WisdomSubskill, diag.sub_skill_id)
    base = (skill.grading_contract_json if skill else None) or {}
    used = {item.get("family_id") for item in diag.evidence_trail_json if isinstance(item, dict)}
    variants = base.get("diagnosis_variants")
    for contract in (base, *(variants if isinstance(variants, list) else diagnosis_seed_variants(base))):
        if not has_verifiable_contract(contract):
            continue
        key = contract.get("template_key") or contract.get("family_id") or contract.get("kind") or contract.get("type")
        family = f"tpl:{skill.id}:{key}"[:120]
        if family in used:
            continue
        public = issue_micro_check(
            db, diag.user_id, session_id=diag.session_id, subject_id=diag.subject_id,
            wisdom_node_id=diag.node_id, sub_skill_id=diag.sub_skill_id, family_id=family,
            diagnosis_contract=contract,
        )
        check = db.get(WisdomMicroCheck, public.check_id)
        _bind(diag, check)
        return check.check_id
    return None


def to_diagnosis_summary(diag: WisdomDiagnosis | WisdomDiagnosisOut | None) -> dict[str, Any] | None:
    """将诊断对象安全投影为前端 SSE/同步对话摘要，严禁包含私有判分契约或原题答案。"""
    if diag is None:
        return None
    return {
        "id": diag.id,
        "phase": diag.phase,
        "version": int(diag.version),
        "probe_count": int(diag.probe_count),
        "drill_count": int(diag.drill_count),
        "active_check_id": diag.active_check_id,
        "locked_root_cause": diag.locked_root_cause,
        "closure_status": diag.closure_status,
    }


def _row_to_snapshot(row: WisdomDiagnosis) -> DiagnosisSnapshot:
    raw_hyps = row.hypotheses_json if isinstance(row.hypotheses_json, list) else []
    hyps = tuple(
        str(item.get("code"))
        for item in raw_hyps
        if isinstance(item, dict) and item.get("code")
    )
    trail = tuple(e for e in (row.evidence_trail_json or []) if isinstance(e, dict))
    reopen_indices = [i for i, e in enumerate(trail) if e.get("note") == "reopened_by_counterexample"]
    segment = trail[reopen_indices[-1] :] if reopen_indices else trail
    fams: list[str] = []
    cand_sig: str | None = row.locked_root_cause
    for entry in segment:
        fam = str(entry.get("family_id") or "").strip()
        if fam and not entry.get("assisted") and fam not in fams:
            fams.append(fam)
        if entry.get("note") == "probe_sig_hit" and entry.get("signature"):
            cand_sig = str(entry["signature"])
        elif entry.get("note") == "reopened_by_counterexample":
            cand_sig = None
    return DiagnosisSnapshot(
        phase=row.phase,  # type: ignore[arg-type]
        version=int(row.version),
        probe_count=int(row.probe_count),
        drill_count=int(row.drill_count),
        hypotheses=hyps,
        candidate_signature=cand_sig,
        probe_families=tuple(fams),
        locked_root_cause=row.locked_root_cause,
        closure_status=row.closure_status,  # type: ignore[arg-type]
        evidence_trail=trail,
        reopen_count=len(reopen_indices),
    )


def _serialize_hypotheses(codes: tuple[str, ...], locked: str | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for code in codes:
        if not code or code in seen:
            continue
        seen.add(code)
        status = "locked" if (locked and code == locked) else ("fallback" if code == "other" else "candidate")
        out.append({"code": code, "status": status})
    return out


def _initial_hypotheses(skill: WisdomSubskill | None) -> list[dict[str, Any]]:
    codes: list[str] = []
    if skill is not None and isinstance(skill.error_signatures_json, list):
        for item in skill.error_signatures_json:
            if isinstance(item, dict):
                code = str(item.get("signature") or item.get("code") or "").strip()
                if code and code not in codes:
                    codes.append(code)
            if len(codes) >= 3:
                break
    if not codes:
        codes.append("core_step_error")
    if "other" not in codes:
        codes.append("other")
    return _serialize_hypotheses(tuple(codes), None)


def _owned_session(db: Session, uid: str, session_id: str) -> ChatSession:
    row = db.get(ChatSession, session_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "未找到指定对话会话")
    return row


def _owned_diagnosis(db: Session, uid: str, diagnosis_id: str) -> WisdomDiagnosis:
    row = db.get(WisdomDiagnosis, diagnosis_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "未找到指定诊断记录")
    return row


def _hydrate_diagnosis_out(db: Session, uid: str, row: WisdomDiagnosis) -> WisdomDiagnosisOut:
    """在安全投影 WisdomDiagnosisOut 时附带未过期/未结束的脱敏 active_check，供前端断点恢复续答。"""
    public_check = None
    if row.active_check_id and row.phase != "closure":
        chk = db.get(WisdomMicroCheck, row.active_check_id)
        if (
            chk is not None
            and chk.user_id == uid
            and chk.session_id == row.session_id
            and chk.status in ("issued", "assisted")
            and chk.outcome is None
            and (chk.expires_at is None or chk.expires_at > now())
        ):
            public_check = to_public_micro_check(chk)
    return WisdomDiagnosisOut.model_validate(row).model_copy(update={"active_check": public_check})


def get_active_diagnosis(
    db: Session,
    user_id: str | None,
    session_id: str,
) -> WisdomDiagnosisOut | None:
    """获取当前会话未结案且未过期的活跃诊断；若已超时则通过 CAS 自动收口。"""
    uid = user_id or current_user_id()
    row = db.scalar(
        select(WisdomDiagnosis).where(
            WisdomDiagnosis.user_id == uid,
            WisdomDiagnosis.session_id == session_id,
            WisdomDiagnosis.phase != "closure",
        )
    )
    if row is None:
        return None
    stamp = now()
    if row.expires_at is not None and stamp > row.expires_at:
        snap = _row_to_snapshot(row)
        trans = advance_diagnosis_state(snap, DiagnosisEvent(kind="timeout"))
        db.execute(
            update(WisdomDiagnosis)
            .where(
                WisdomDiagnosis.id == row.id,
                WisdomDiagnosis.user_id == uid,
                WisdomDiagnosis.version == row.version,
            )
            .values(
                phase=trans.snapshot.phase,
                version=trans.snapshot.version,
                closure_status=trans.snapshot.closure_status,
                active_check_id=None,
                evidence_trail_json=list(trans.snapshot.evidence_trail),
                updated_at=stamp,
            )
        )
        db.flush()
        return None
    return _hydrate_diagnosis_out(db, uid, row)


def start_or_resume_diagnosis(
    db: Session,
    user_id: str | None,
    body: WisdomDiagnosisStartIn,
) -> WisdomDiagnosisOut:
    """开启或恢复当前会话的 5 态诊断状态机，并尝试签发首道微检验。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    lock_check_write(db)
    _owned_session(db, uid, body.session_id)

    active = get_active_diagnosis(db, uid, body.session_id)
    if active is not None:
        if active.active_check is None:
            row = db.get(WisdomDiagnosis, active.id)
            if row.active_check_id:
                row.active_check_id = None
                row.version += 1
            row.active_check_id = _issue_next(db, row)
            return _hydrate_diagnosis_out(db, uid, row)
        return active

    subject = db.get(Subject, body.subject_id) if body.subject_id else None
    if body.subject_id and (subject is None or subject.user_id != uid):
        raise HTTPException(404, "未找到指定学科")
    node = db.get(WisdomNode, body.node_id) if body.node_id else None
    if body.node_id and (node is None or node.user_id != uid):
        raise HTTPException(404, "未找到指定主干节点")
    skill = db.get(WisdomSubskill, body.sub_skill_id) if body.sub_skill_id else None
    if body.sub_skill_id and (skill is None or skill.user_id != uid):
        raise HTTPException(404, "未找到指定子技能")

    resolved_subject_id = (
        (subject.id if subject else None)
        or (node.subject_id if node else None)
        or (skill.subject_id if skill else None)
    )
    if resolved_subject_id and node and node.subject_id != resolved_subject_id:
        raise HTTPException(422, "主干节点与指定学科不匹配")
    if resolved_subject_id and skill and skill.subject_id != resolved_subject_id:
        raise HTTPException(422, "子技能与指定学科不匹配")
    if node and skill:
        bound = db.scalar(
            select(WisdomNodeSkill).where(
                WisdomNodeSkill.node_id == node.id,
                WisdomNodeSkill.sub_skill_id == skill.id,
            )
        )
        if bound is None:
            raise HTTPException(422, "子技能未绑定到指定主干节点")

    if skill is None and node is not None:
        skill = db.scalar(
            select(WisdomSubskill)
            .join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id)
            .where(WisdomNodeSkill.node_id == node.id)
            .limit(1)
        )
    if node is None and skill is not None:
        node = db.scalar(
            select(WisdomNode)
            .join(WisdomNodeSkill, WisdomNodeSkill.node_id == WisdomNode.id)
            .where(WisdomNodeSkill.sub_skill_id == skill.id)
            .limit(1)
        )
    if node is None and resolved_subject_id and skill is None:
        node = db.scalar(
            select(WisdomNode)
            .where(WisdomNode.user_id == uid, WisdomNode.subject_id == resolved_subject_id, WisdomNode.status == "active")
            .order_by(WisdomNode.spine_order.asc())
            .limit(1)
        )
        if node is None:
            rebuild_subject_spine(db, uid, resolved_subject_id)
            node = db.scalar(
                select(WisdomNode)
                .where(WisdomNode.user_id == uid, WisdomNode.subject_id == resolved_subject_id, WisdomNode.status == "active")
                .order_by(WisdomNode.spine_order.asc())
                .limit(1)
            )
        if node is not None and skill is None:
            skill = db.scalar(
                select(WisdomSubskill)
                .join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id)
                .where(WisdomNodeSkill.node_id == node.id)
                .limit(1)
            )

    prior_closed = (
        db.scalar(
            select(WisdomDiagnosis)
            .where(
                WisdomDiagnosis.user_id == uid,
                WisdomDiagnosis.session_id == body.session_id,
                WisdomDiagnosis.phase == "closure",
            )
            .order_by(WisdomDiagnosis.updated_at.desc())
            .limit(1)
        )
        if body.reopen_if_closed
        else None
    )
    stamp = now()
    initial_trail: list[dict[str, Any]] = []
    if prior_closed is not None:
        initial_trail.append({
            "from_phase": "closure",
            "kind": "reopen",
            "prior_diagnosis_id": prior_closed.id,
            "note": "manual_reopen",
        })

    row = WisdomDiagnosis(
        user_id=uid,
        session_id=body.session_id,
        subject_id=resolved_subject_id,
        node_id=node.id if node else None,
        sub_skill_id=skill.id if skill else None,
        phase="probe",
        version=1,
        probe_count=0,
        drill_count=0,
        locked_root_cause=None,
        closure_status=None,
        hypotheses_json=_initial_hypotheses(skill),
        evidence_trail_json=initial_trail,
        started_at=stamp,
        expires_at=stamp + timedelta(minutes=DIAGNOSIS_TTL_MINUTES),
        updated_at=stamp,
    )
    db.add(row)
    db.flush()
    row.active_check_id = _issue_next(db, row)
    return _hydrate_diagnosis_out(db, uid, row)


def advance_diagnosis_on_check_submit(
    db: Session,
    row: WisdomDiagnosis | None,
    check: WisdomMicroCheck,
    *,
    is_guess: bool,
    stamp: datetime,
) -> WisdomDiagnosisOut | None:
    """Advance the bound diagnosis and issue its next card in the submission transaction."""
    if row is None:
        return None
    event = DiagnosisEvent(
        kind="attempt",
        outcome=check.outcome,  # type: ignore[arg-type]
        matched_signature=check.matched_signature,
        family_id=check.family_id,
        used_hint=check.status == "assisted",
        is_guess=is_guess,
        check_id=check.check_id,
    )
    snap = _row_to_snapshot(row)
    if row.phase == "closure":
        new_hyps = (check.matched_signature, "other") if check.matched_signature else ()
        trans = reopen_diagnosis_snapshot(snap, event, new_hypotheses=new_hyps)
        if trans.snapshot.phase == "closure":
            return None
        row.expires_at = stamp + timedelta(minutes=DIAGNOSIS_TTL_MINUTES)
    else:
        trans = advance_diagnosis_state(snap, event)

    next_snap = trans.snapshot
    row.phase = next_snap.phase
    row.version = next_snap.version
    row.probe_count = next_snap.probe_count
    row.drill_count = next_snap.drill_count
    row.locked_root_cause = next_snap.locked_root_cause
    row.closure_status = next_snap.closure_status
    row.hypotheses_json = _serialize_hypotheses(next_snap.hypotheses, next_snap.locked_root_cause)
    row.evidence_trail_json = list(next_snap.evidence_trail)
    row.updated_at = stamp
    row.active_check_id = _issue_next(db, row)
    return _hydrate_diagnosis_out(db, check.user_id, row)


def exit_diagnosis(
    db: Session,
    user_id: str | None,
    diagnosis_id: str,
) -> WisdomDiagnosisExitOut:
    """用户显式退出诊断：通过 version CAS 原子置为 closure(skipped) 并切换 DIRECT_EXPLAIN。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    stamp = lock_check_write(db)
    row = _owned_diagnosis(db, uid, diagnosis_id)
    if row.phase == "closure":
        return WisdomDiagnosisExitOut(
            id=row.id,
            session_id=row.session_id,
            phase="closure",
            version=int(row.version),
            closure_status=row.closure_status or "skipped",  # type: ignore[arg-type]
            next_action="DIRECT_EXPLAIN",
            updated_at=row.updated_at,
        )

    snap = _row_to_snapshot(row)
    trans = advance_diagnosis_state(snap, DiagnosisEvent(kind="exit"))
    claim = db.execute(
        update(WisdomDiagnosis)
        .where(
            WisdomDiagnosis.id == row.id,
            WisdomDiagnosis.user_id == uid,
            WisdomDiagnosis.version == row.version,
        )
        .values(
            phase="closure",
            version=trans.snapshot.version,
            active_check_id=None,
            closure_status="skipped",
            evidence_trail_json=list(trans.snapshot.evidence_trail),
            updated_at=stamp,
        )
    )
    if claim.rowcount != 1:
        raise HTTPException(409, "诊断状态已由并发请求更新，请刷新后重试")
    db.flush()
    return WisdomDiagnosisExitOut(
        id=row.id,
        session_id=row.session_id,
        phase="closure",
        version=trans.snapshot.version,
        closure_status="skipped",
        next_action="DIRECT_EXPLAIN",
        updated_at=stamp,
    )
