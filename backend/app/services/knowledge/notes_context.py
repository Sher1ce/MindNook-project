"""知域：笔记固定读取配方，公开资料白名单与作答范围守卫。"""
import hashlib
import json
import re
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import exists, func, select

from ...models.curation_models import active_chunk
from ...models.memory_models import LearnerMemory
from ...models import (
    Chapter, ChatMessage, ChatSession, Chunk, Course, CourseLesson, Document,
    KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion,
    LessonPoint, MistakeState, Question, Quiz, QuizAttempt, Subject, TeachingSession,
)
from ...models.wisdom_models import WisdomNode, WisdomNodePoint, WisdomNodeSkill, WisdomSubskill
from ..agent.ai_contract import safe_error_code
from .mastery_policy import is_weak, status_of

ANSWER_TEXT = re.compile(r"答案|解答|解析|answer\s*key|solution|rubric|checkpoint|检查点", re.I)


def owned(db, model, identifier, user_id):
    row = db.get(model, identifier)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "未找到指定记录")
    return row


@dataclass
class NoteScope:
    user_id: str
    subject_id: str
    course_id: str | None
    lesson_id: str | None
    chapter_key: str
    title: str
    point_ids: list[str]
    document_ids: list[str]

    def snapshot(self):
        return {"point_ids": self.point_ids, "document_ids": self.document_ids}


def resolve_scope(db, user_id, body):
    lesson = owned(db, CourseLesson, body.lesson_id, user_id) if body.lesson_id else None
    course = owned(db, Course, lesson.course_id, user_id) if lesson else None
    identifiers = sorted(set(body.point_ids or db.scalars(select(LessonPoint.point_id).where(
        LessonPoint.lesson_id == lesson.id)).all()))
    points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.id.in_(identifiers),
                                                       KnowledgePoint.user_id == user_id)))
    if len(points) != len(identifiers):
        raise HTTPException(404, "未找到指定知识点")
    if len(points) > 50:
        raise HTTPException(422, "单次笔记最多包含 50 个知识点")
    subjects = {point.subject_id for point in points}
    subject_id = course.subject_id if course else next(iter(subjects), None)
    if not subject_id or subjects - {subject_id}:
        raise HTTPException(422, "笔记范围必须属于同一学科")
    subject = owned(db, Subject, subject_id, user_id)
    doc_ids = sorted(set(db.scalars(select(KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id.in_(identifiers)))))
    if course:
        allowed = set(course.source_document_ids or [])
        doc_ids = sorted(set(doc_ids) & allowed) if identifiers else sorted(allowed)
    # 不按学科退全库；课程许可与知识点关联取交集。
    docs = list(db.scalars(select(Document).where(Document.id.in_(doc_ids),
        Document.user_id == user_id, Document.subject_id == subject_id)))
    doc_ids = sorted(doc.id for doc in docs)
    chapter_ids = {doc.chapter_id for doc in docs}
    chapter = db.get(Chapter, next(iter(chapter_ids))) if len(chapter_ids) == 1 else None
    if chapter and (chapter.user_id != user_id or chapter.subject_id != subject_id):
        chapter = None
    title = (lesson.title if lesson else chapter.name if chapter else
             "、".join(point.name for point in sorted(points, key=lambda point: point.id)[:3]))
    if title.strip() == "未命名笔记":
        title = ""
    title = title.strip() or (course.title.strip() if course else subject.name.strip())
    if not title or title == "未命名笔记":
        raise HTTPException(422, "请先为章节或讲次命名")
    key = "lesson:" + lesson.id if lesson else "points:" + hashlib.sha256(
        json.dumps(identifiers).encode()).hexdigest()
    return NoteScope(user_id, subject_id, course.id if course else None,
                     lesson.id if lesson else None, key, title[:200], identifiers, doc_ids), points


def guard_assessment(db, scope):
    """无法证明资料与活动测验隔离时，拒绝整科学习材料辅助。"""
    active = db.scalar(select(TeachingSession.id).where(
        TeachingSession.user_id == scope.user_id, TeachingSession.subject_id == scope.subject_id,
        TeachingSession.status != "done").limit(1))
    point_questions = select(KnowledgePointQuestion.question_id).where(
        KnowledgePointQuestion.knowledge_point_id.in_(scope.point_ids))
    # 资料范围内任何未提交题组都锁定；覆盖题目来源为空但 quiz.document_ids 已绑定的场景。
    values = func.json_each(Quiz.document_ids).table_valued("value")
    quiz_in_docs = exists(select(1).select_from(values).where(values.c.value.in_(scope.document_ids)))
    pending = db.scalar(select(Quiz.id).where(
        Quiz.user_id == scope.user_id,
        ~exists(select(QuizAttempt.id).where(QuizAttempt.quiz_id == Quiz.id,
                                           QuizAttempt.user_id == scope.user_id)),
        quiz_in_docs | Quiz.id.in_(select(Question.quiz_id).where(
            Question.user_id == scope.user_id,
            Question.source_document_id.in_(scope.document_ids) | Question.id.in_(point_questions)))
    ).limit(1))
    if active or pending:
        raise HTTPException(409, "当前范围存在未结束的作答，完成后再查看或生成笔记")


def read_sources(db, scope):
    if scope.chapter_key.startswith("chat:"):
        key = scope.chapter_key[5:]
        messages = db.scalars(select(ChatMessage.id).join(ChatSession).where(
            ChatMessage.user_id == scope.user_id, ChatSession.user_id == scope.user_id,
            ChatSession.id == key, ChatSession.deleted_at.is_(None)))
        return [{"source": i, "locator": scope.chapter_key} for i in messages]
    rows = db.execute(select(Chunk, Document).join(Document).where(
        active_chunk(), Chunk.user_id == scope.user_id, Document.user_id == scope.user_id,
        Document.subject_id == scope.subject_id, Document.id.in_(scope.document_ids),
        Document.status == "ready", Document.source_type.not_in(("archive", "quiz", "mistake", "note")),
    ).order_by(Document.id, Chunk.ordinal, Chunk.id).limit(80))
    sources = []
    for chunk, doc in rows:
        metadata = " ".join([doc.title or "", doc.filename or "", chunk.heading or "",
                             " ".join(str(tag) for tag in doc.tags or [])])
        if not chunk.text.strip() or ANSWER_TEXT.search(metadata + " " + chunk.text):
            continue
        sources.append({"source": "chunk:" + chunk.id,
                        "locator": (chunk.locator or f"片段 {chunk.ordinal + 1}")[:300],
                        "document_id": doc.id, "version": doc.updated_at.isoformat(),
                        "text": chunk.text[:800]})
        if len(sources) >= 8:
            break
    return sources


def context_for(db, scope, points):
    sources = read_sources(db, scope)
    if not sources:
        raise HTTPException(422, "当前范围没有可引用的公开资料片段，请先关联资料")
    mistakes = list(db.scalars(select(MistakeState).where(
        MistakeState.user_id == scope.user_id, MistakeState.subject_id == scope.subject_id,
    ).order_by(MistakeState.updated_at.desc(), MistakeState.id).limit(100)))
    trouble = [{"mistake_id": item.id, "point_ids": sorted(set(item.point_ids or []) & set(scope.point_ids)),
                "safe_error_code": safe_error_code(item.cause)}
               for item in mistakes if set(item.point_ids or []) & set(scope.point_ids)][:8]
    # 老消息没有章节 scope：只使用资料集合完全属于本范围的会话，且仅投影话题，不注入原文。
    history = []
    messages = db.execute(select(ChatMessage, ChatSession).join(ChatSession).where(
        ChatMessage.user_id == scope.user_id, ChatSession.user_id == scope.user_id,
        ChatMessage.role == "user").order_by(ChatMessage.created_at.desc()).limit(60))
    for message, session in messages:
        if not session.document_ids or not set(session.document_ids) <= set(scope.document_ids):
            continue
        names = [point.name for point in points if point.name in message.content]
        if names:
            history.append({"message_id": message.id, "topic_summary": "关于" + "、".join(names[:3]) + "的提问",
                            "asked_at": message.created_at.isoformat()})
        if len(history) >= 3:
            break
    result = {"title": scope.title, "sources": sources, "mistakes": trouble,
              "mastery": [{"point_id": point.id, "name": point.name[:100],
                           "stage": status_of(point), "weak": is_weak(point),
                           "wrong_count": point.wrong_count, "calibrated": bool(point.calibrated)}
                          for point in sorted(points, key=lambda point: point.id)],
              "question_history": history}
    if scope.point_ids:
        matched_nodes = list(db.scalars(
            select(WisdomNode).join(WisdomNodePoint, WisdomNodePoint.node_id == WisdomNode.id).where(
                WisdomNode.user_id == scope.user_id, WisdomNode.subject_id == scope.subject_id,
                WisdomNode.status == "active", WisdomNodePoint.point_id.in_(scope.point_ids),
            ).order_by(WisdomNode.spine_order.asc()).limit(6)
        ))
        if matched_nodes:
            node_ids = [n.id for n in matched_nodes]
            weak_skills = list(db.scalars(
                select(WisdomSubskill.title).join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id)
                .join(LearnerMemory, LearnerMemory.sub_skill_id == WisdomSubskill.id).where(
                    WisdomNodeSkill.node_id.in_(node_ids), LearnerMemory.user_id == scope.user_id,
                    LearnerMemory.status == "active", LearnerMemory.memory_kind.in_(("wisdom_chapter", "failure_mode")),
                ).limit(6)
            ))
            result["wisdom_focus"] = {
                "spine_nodes": [{"node_id": n.id, "title": n.title[:100], "spine_order": n.spine_order} for n in matched_nodes],
                "weak_subskills": [t[:100] for t in dict.fromkeys(weak_skills)],
            }
    return result


def scope_for_note(note):
    return NoteScope(note.user_id, note.subject_id, note.course_id, note.lesson_id,
                     note.chapter_key, note.title, note.scope_json["point_ids"],
                     note.scope_json["document_ids"])


def check_citations(content, sources):
    allowed = {(item["source"], item["locator"]) for item in sources}
    if not content.citations or any((item.source, item.locator) not in allowed for item in content.citations):
        raise ValueError("引用必须来自本次公开资料白名单，source 与 locator 须精确匹配")


def attach_document_ids(citations, sources):
    """公开 citation 补 document_id：以 read_sources 权威映射为准，覆盖模型自报值。"""
    mapping = {(item["source"], item["locator"]): item.get("document_id") for item in sources}
    enriched = []
    for citation in citations:
        data = citation.model_dump() if hasattr(citation, "model_dump") else dict(citation)
        data["document_id"] = mapping.get((data["source"], data["locator"]))
        enriched.append(data)
    return enriched
