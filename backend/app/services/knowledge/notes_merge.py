"""知域：通过章节笔记公开契约合并和导出学科笔记。"""
from datetime import timezone

import yaml
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ...models import AiNote, Subject, now
from ...schemas.notes import MergedChapterMeta, NoteOut, SubjectMergeIn, SubjectMergeOut
from . import notes_agent
from .notes_context import owned


def _eligible_ids(db: Session, user_id: str, body: SubjectMergeIn) -> tuple[list[str], int]:
    statuses = ("confirmed", "draft") if body.include_drafts else ("confirmed",)
    eligible = and_(
        AiNote.status.in_(statuses),
        AiNote.generation_token.is_(None),
        # merged: 命名空间保留给合并产物；本服务直接返回 Markdown。
        ~AiNote.chapter_key.startswith("merged:"),
    )
    scoped = select(AiNote.id).where(AiNote.user_id == user_id, AiNote.subject_id == body.subject_id)
    if body.note_ids is None:
        return list(db.scalars(scoped.where(eligible).order_by(AiNote.created_at, AiNote.id))), 0

    requested = list(dict.fromkeys(body.note_ids))
    candidates = dict(db.execute(scoped.add_columns(eligible).where(AiNote.id.in_(requested))).all())
    if len(candidates) != len(requested):
        raise HTTPException(404, "未找到指定笔记")
    selected = [note_id for note_id in requested if candidates[note_id]]
    return selected, len(requested) - len(selected)


def _bullets(items: list[str]) -> str:
    return "\n".join("- " + "\n  ".join(item.splitlines()) for item in items)


def _chapter_markdown(note: NoteOut) -> str:
    content = note.content_json
    citations = []
    for citation in content.citations:
        label = f"{citation.source} · {citation.locator}"
        if citation.document_id:
            label += f"（资料 ID {citation.document_id}）"
        citations.append(label)
    sections = (
        ("摘要", content.summary),
        ("要点", _bullets(content.points)),
        ("为什么重要", content.why_it_matters),
        ("如何使用", content.how_to_use),
        ("易错点", _bullets(content.pitfalls)),
        ("例题", content.example.question),
        ("自测", _bullets([item.q for item in content.self_check])),
        ("引用", _bullets(citations)),
    )
    heading = "## " + " ".join(note.title.splitlines())
    return "\n\n".join([heading, *(f"### {name}\n\n{value}" for name, value in sections)])


def merge_subject_notes(db: Session, user_id: str, body: SubjectMergeIn) -> SubjectMergeOut:
    """从受测验锁保护的公开笔记生成导出文本。"""
    subject = owned(db, Subject, body.subject_id, user_id)
    note_ids, skipped = _eligible_ids(db, user_id, body)
    if not note_ids:
        raise HTTPException(422, "没有可合并的章节笔记")

    try:
        notes = [notes_agent.public_note(notes_agent.get_note(db, note_id, user_id)) for note_id in note_ids]
    except (KeyError, ValidationError):
        raise HTTPException(422, "章节笔记内容或范围无效，无法合并") from None

    chapters = [MergedChapterMeta(
        note_id=note.id, title=note.title, chapter_key=note.chapter_key, status=note.status,
        version=note.version, updated_at=note.updated_at, citations_count=len(note.content_json.citations),
    ) for note in notes]
    front_matter = {
        "subject_id": subject.id,
        "subject_name": subject.name,
        "merged_at": now().replace(tzinfo=timezone.utc).isoformat(),
        "chapter_count": len(chapters),
        "chapters": [{
            "note_id": note.id, "title": note.title, "version": note.version, "status": note.status,
            "citations": [citation.model_dump() for citation in note.content_json.citations],
        } for note in notes],
    }
    yaml_text = yaml.safe_dump(front_matter, allow_unicode=True, sort_keys=False)
    title = f"{subject.name} · 学科笔记"
    heading = "# " + " ".join(title.splitlines())
    markdown = "\n\n".join([f"---\n{yaml_text}---", heading, *map(_chapter_markdown, notes)]) + "\n"
    citations = {
        (citation.source, citation.locator, citation.document_id): citation
        for note in notes for citation in note.content_json.citations
    }
    warnings = []
    if skipped:
        warnings.append(f"已跳过 {skipped} 条当前不可合并的笔记。")
    if any(note.degraded for note in notes):
        warnings.append("部分章节为提纲笔记，内容待补充。")
    return SubjectMergeOut(
        subject_id=subject.id, subject_name=subject.name, title=title, chapter_count=len(chapters),
        chapters=chapters, citations=list(citations.values()), markdown=markdown, warnings=warnings,
    )
