"""资域：S1 资料教学画像（用途角色、考试阶段推断、用户备注绑定与版本修订失效）。"""
from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models import Document, now
from ...models.wisdom_models import (
    DOCUMENT_ROLES,
    DOCUMENT_STAGES,
    DocumentProfile,
    WisdomJob,
    WisdomProfileAnchor,
)

__all__ = [
    "infer_role_and_stage",
    "upsert_document_profile",
    "get_document_profile",
    "list_document_profiles",
    "bump_wisdom_revision",
]

_MIDTERM_RE = re.compile(r"(半期|期中|中段|midterm)", re.IGNORECASE)
_FINAL_RE = re.compile(r"(期末|终考|总复习|final)", re.IGNORECASE)
_EXAM_PAPER_RE = re.compile(r"(真题|试卷|考卷|考题|模拟卷|试题|半期题|期中题|期末题)", re.IGNORECASE)
_EXERCISE_RE = re.compile(r"(习题|练习|题集|作业|题库|刷题|exercise)", re.IGNORECASE)
_SUMMARY_RE = re.compile(r"(总结|大纲|考纲|提纲|公式表|速查|summary)", re.IGNORECASE)
_LECTURE_RE = re.compile(r"(讲义|教材|课件|课本|课堂|第[一二三四五六七八九十\d]+[章讲节]|lecture)", re.IGNORECASE)


def _owned_doc(db: Session, document_id: str, user_id: str | None = None) -> Document:
    uid = user_id or current_user_id()
    doc = db.get(Document, document_id)
    if doc is None or doc.user_id != uid:
        raise HTTPException(404, "未找到指定资料")
    return doc


def infer_role_and_stage(text: str | None) -> tuple[str, str]:
    """根据用户备注与资料标题做 0-LLM 确定性角色与考试阶段推断。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return "unknown", "unknown"

    if _MIDTERM_RE.search(cleaned):
        stage = "midterm"
    elif _FINAL_RE.search(cleaned):
        stage = "final"
    elif _EXAM_PAPER_RE.search(cleaned) or _EXERCISE_RE.search(cleaned) or _SUMMARY_RE.search(cleaned) or _LECTURE_RE.search(cleaned):
        stage = "general"
    else:
        stage = "unknown"

    if stage == "midterm" and (_EXAM_PAPER_RE.search(cleaned) or _EXERCISE_RE.search(cleaned)):
        role = "midterm_exam"
    elif stage == "final" and (_EXAM_PAPER_RE.search(cleaned) or _EXERCISE_RE.search(cleaned)):
        role = "final_exam"
    elif _EXAM_PAPER_RE.search(cleaned):
        role = "midterm_exam" if stage == "midterm" else ("final_exam" if stage == "final" else "exercise")
    elif _EXERCISE_RE.search(cleaned):
        role = "exercise"
    elif _SUMMARY_RE.search(cleaned):
        role = "summary"
    elif _LECTURE_RE.search(cleaned):
        role = "lecture"
    elif stage == "midterm":
        role = "midterm_exam"
    elif stage == "final":
        role = "final_exam"
    else:
        role = "unknown"

    return role, stage


def upsert_document_profile(
    db: Session,
    document_id: str,
    *,
    user_note: str = "",
    role: str | None = None,
    stage: str | None = None,
    intent_source: str = "user_note",
    note_message_id: str | None = None,
    user_id: str | None = None,
    expected_revision: int | None = None,
    profile_json: dict[str, Any] | None = None,
) -> DocumentProfile:
    """创建或更新资料教学画像，同步当前 wisdom_source_revision 并置 ready。"""
    doc = _owned_doc(db, document_id, user_id)
    current_rev = int(doc.wisdom_source_revision or 0)
    if expected_revision is not None and expected_revision != current_rev:
        raise HTTPException(409, "资料版本已更新，请刷新后重试")

    note_clean = (user_note or "").strip()[:2000]
    inferred_role, inferred_stage = infer_role_and_stage(f"{note_clean} {doc.title or ''}")

    resolved_role = (
        role if (role in DOCUMENT_ROLES and role != "unknown")
        else (inferred_role if inferred_role != "unknown" else (role if role in DOCUMENT_ROLES else "unknown"))
    )
    resolved_stage = (
        stage if (stage in DOCUMENT_STAGES and stage != "unknown")
        else (inferred_stage if inferred_stage != "unknown" else (stage if stage in DOCUMENT_STAGES else "unknown"))
    )

    row = db.get(DocumentProfile, doc.id)
    stamp = now()
    if row is None:
        row = DocumentProfile(
            document_id=doc.id,
            user_id=doc.user_id,
            role=resolved_role,
            stage=resolved_stage,
            intent_source=intent_source or "user_note",
            user_note=note_clean,
            note_message_id=note_message_id,
            profile_status="ready",
            source_revision=current_rev,
            profile_json=dict(profile_json or {}),
            created_at=stamp,
            updated_at=stamp,
        )
        db.add(row)
    else:
        row.role = resolved_role
        row.stage = resolved_stage
        row.intent_source = intent_source or row.intent_source or "user_note"
        row.user_note = note_clean
        if note_message_id is not None:
            row.note_message_id = note_message_id
        row.profile_status = "ready"
        row.source_revision = current_rev
        if profile_json is not None:
            row.profile_json = dict(profile_json)
        row.updated_at = stamp
    db.flush()
    row.document_title = doc.title or ""
    row.subject_id = doc.subject_id
    return row


def get_document_profile(
    db: Session, document_id: str, *, user_id: str | None = None
) -> DocumentProfile:
    """获取单份资料的教学画像；若尚未显式建档则按标题推断返回只读默认画像。"""
    doc = _owned_doc(db, document_id, user_id)
    row = db.get(DocumentProfile, doc.id)
    if row is not None:
        row.user_note = row.user_note or ""
        row.document_title = doc.title or ""
        row.subject_id = doc.subject_id
        return row
    inferred_role, inferred_stage = infer_role_and_stage(doc.title or "")
    stamp = doc.updated_at or doc.created_at or now()
    default_row = DocumentProfile(
        document_id=doc.id,
        user_id=doc.user_id,
        role=inferred_role,
        stage=inferred_stage,
        intent_source="auto",
        user_note="",
        note_message_id=None,
        profile_status="pending",
        source_revision=int(doc.wisdom_source_revision or 0),
        profile_json={},
        created_at=stamp,
        updated_at=stamp,
    )
    default_row.document_title = doc.title or ""
    default_row.subject_id = doc.subject_id
    return default_row


def list_document_profiles(
    db: Session,
    user_id: str | None = None,
    *,
    subject_id: str | None = None,
    stage: str | None = None,
    role: str | None = None,
) -> list[dict[str, Any]]:
    """列出用户资料画像（含资料标题与学科归属），供智慧库脉络视图与路由筛选使用。"""
    uid = user_id or current_user_id()
    stmt = (
        select(DocumentProfile, Document)
        .join(Document, Document.id == DocumentProfile.document_id)
        .where(
            DocumentProfile.user_id == uid,
            Document.user_id == uid,
            Document.superseded_by.is_(None),
        )
    )
    if subject_id is not None:
        stmt = stmt.where(Document.subject_id == subject_id)
    if stage is not None:
        stmt = stmt.where(DocumentProfile.stage == stage)
    if role is not None:
        stmt = stmt.where(DocumentProfile.role == role)

    stmt = stmt.order_by(DocumentProfile.updated_at.desc(), Document.created_at.desc())
    items: list[dict[str, Any]] = []
    for profile, doc in db.execute(stmt).all():
        items.append({
            "document_id": profile.document_id,
            "document_title": doc.title,
            "subject_id": doc.subject_id,
            "role": profile.role,
            "stage": profile.stage,
            "intent_source": profile.intent_source,
            "user_note": profile.user_note or "",
            "profile_status": profile.profile_status,
            "source_revision": int(profile.source_revision or 0),
            "updated_at": profile.updated_at.isoformat() if hasattr(profile.updated_at, "isoformat") else str(profile.updated_at),
        })
    return items


def bump_wisdom_revision(
    db: Session, document_id: str, *, user_id: str | None = None
) -> int:
    """资料改挂、重切片、勘误或退役时同事务递增 wisdom_source_revision 并淘汰旧版锚点与陈旧任务。"""
    doc = _owned_doc(db, document_id, user_id)
    new_rev = int(doc.wisdom_source_revision or 0) + 1
    doc.wisdom_source_revision = new_rev
    doc.updated_at = now()

    profile = db.get(DocumentProfile, doc.id)
    if profile is not None and profile.source_revision < new_rev:
        profile.profile_status = "stale"
        profile.updated_at = now()

    db.query(WisdomProfileAnchor).filter(
        WisdomProfileAnchor.document_id == doc.id,
        WisdomProfileAnchor.source_revision < new_rev,
    ).delete(synchronize_session=False)

    db.execute(
        update(WisdomJob)
        .where(
            WisdomJob.document_id == doc.id,
            WisdomJob.expected_revision.is_not(None),
            WisdomJob.expected_revision < new_rev,
            WisdomJob.status.in_(("queued", "running")),
        )
        .values(status="stale", updated_at=now())
    )
    db.flush()
    return new_rev
