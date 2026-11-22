"""知域：S1-B 5 态多轮诊断状态机服务（version CAS 乐观锁、跨重启恢复与反证重开）。"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ChatSession, Subject, now
from ..wisdom_models import (
    WisdomDiagnosis,
    WisdomMicroCheck,
    WisdomNode,
    WisdomNodeSkill,
    WisdomSubskill,
)
from ..wisdom_schemas import (
    WisdomDiagnosisExitOut,
    WisdomDiagnosisOut,
    WisdomDiagnosisStartIn,
    to_public_micro_check,
)
from . import exam_guard
from .wisdom_graph_algo import (
    DiagnosisEvent,
    DiagnosisSnapshot,
    advance_diagnosis_state,
    reopen_diagnosis_snapshot,
)
from .wisdom_spine import rebuild_subject_spine

__all__ = [
    "DIAGNOSIS_TTL_MINUTES",
    "to_diagnosis_summary",
    "get_active_diagnosis",
    "start_or_resume_diagnosis",
    "advance_diagnosis_on_check_submit",
    "exit_diagnosis",
]

DIAGNOSIS_TTL_MINUTES = 120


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
            and chk.status in ("issued", "assisted")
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
    uid = user_id or get_settings().default_user_id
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
    uid = user_id or get_settings().default_user_id
    _owned_session(db, uid, body.session_id)

    active = get_active_diagnosis(db, uid, body.session_id)
    if active is not None:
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
    if node is None and resolved_subject_id:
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

    active_check_id: str | None = None
    if skill is not None:
        from .wisdom_micro_checks import issue_micro_check

        mc = issue_micro_check(
            db,
            uid,
            session_id=body.session_id,
            subject_id=resolved_subject_id,
            wisdom_node_id=node.id if node else None,
            sub_skill_id=skill.id,
            prompt_hint=body.question or None,
            allow_none=True,
        )
        if mc is not None:
            active_check_id = mc.check_id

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
        active_check_id=active_check_id,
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
    return _hydrate_diagnosis_out(db, uid, row)


def advance_diagnosis_on_check_submit(
    db: Session,
    user_id: str | None,
    *,
    session_id: str,
    check_id: str,
    family_id: str,
    outcome: str,
    matched_signature: str | None,
    used_hint: bool,
    used_answer: bool,
    is_guess: bool,
    expected_version: int | None = None,
) -> WisdomDiagnosisOut | None:
    """微检验提交后通过 version CAS 原子推进 5 态诊断机（含独立反证安全重开）。"""
    uid = user_id or get_settings().default_user_id
    row = db.scalar(
        select(WisdomDiagnosis).where(
            WisdomDiagnosis.user_id == uid,
            WisdomDiagnosis.session_id == session_id,
            WisdomDiagnosis.phase != "closure",
        )
    )
    event = DiagnosisEvent(
        kind="attempt",
        outcome=outcome if outcome in ("pass", "signature_error", "other_wrong", "abstain") else "abstain",  # type: ignore[arg-type]
        matched_signature=matched_signature,
        family_id=family_id or "",
        used_hint=bool(used_hint),
        used_answer=bool(used_answer),
        is_guess=bool(is_guess),
        check_id=check_id,
    )

    reopening = False
    if row is None:
        if used_hint or used_answer or is_guess or outcome not in ("signature_error", "other_wrong"):
            return None
        closed = db.scalar(
            select(WisdomDiagnosis)
            .where(
                WisdomDiagnosis.user_id == uid,
                WisdomDiagnosis.session_id == session_id,
                WisdomDiagnosis.phase == "closure",
            )
            .order_by(WisdomDiagnosis.updated_at.desc())
            .limit(1)
        )
        if closed is None:
            return None
        row = closed
        reopening = True

    if expected_version is not None and int(row.version) != int(expected_version):
        raise HTTPException(409, "诊断状态版本已变化（并发冲突），请刷新后重试")

    snap = _row_to_snapshot(row)
    if reopening:
        new_hyps = (matched_signature, "other") if matched_signature else ()
        trans = reopen_diagnosis_snapshot(snap, event, new_hypotheses=new_hyps)
        if trans.snapshot.phase == "closure":
            return None
    else:
        trans = advance_diagnosis_state(snap, event)

    next_snap = trans.snapshot
    stamp = now()
    next_expires = stamp + timedelta(minutes=DIAGNOSIS_TTL_MINUTES) if reopening else row.expires_at
    claim = db.execute(
        update(WisdomDiagnosis)
        .where(
            WisdomDiagnosis.id == row.id,
            WisdomDiagnosis.user_id == uid,
            WisdomDiagnosis.version == row.version,
        )
        .values(
            phase=next_snap.phase,
            version=next_snap.version,
            probe_count=next_snap.probe_count,
            drill_count=next_snap.drill_count,
            active_check_id=None,
            locked_root_cause=next_snap.locked_root_cause,
            closure_status=next_snap.closure_status,
            hypotheses_json=_serialize_hypotheses(next_snap.hypotheses, next_snap.locked_root_cause),
            evidence_trail_json=list(next_snap.evidence_trail),
            expires_at=next_expires,
            updated_at=stamp,
        )
    )
    if claim.rowcount != 1:
        raise HTTPException(409, "诊断状态已由并发请求更新，请刷新后重试")

    db.expire(row)
    reloaded = db.get(WisdomDiagnosis, row.id)
    return _hydrate_diagnosis_out(db, uid, reloaded)


def exit_diagnosis(
    db: Session,
    user_id: str | None,
    diagnosis_id: str,
) -> WisdomDiagnosisExitOut:
    """用户显式退出诊断：通过 version CAS 原子置为 closure(skipped) 并切换 DIRECT_EXPLAIN。"""
    exam_guard.guard(db)
    uid = user_id or get_settings().default_user_id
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
    stamp = now()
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
