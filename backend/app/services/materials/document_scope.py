"""资域：资料归属解析（学科 → 课程 → 讲次），只读反推、不写 Document 表。

决策 §20 要求资料库按「学科 → 课程 → 讲次 → 资料」分组，但 `Document` 只有
subject_id / chapter_id。本模块按现有事实反推课程与课时归属，每次请求重新计算，
不新增字段、不落库；判定不了就返回空归属并给 reason 标注，避免把不确定的
归属硬写入资料表（也避免迁移）。

证据与分数（越高越强）：
1. `Course.source_document_ids` 直接列明该资料：+6（课程来源）
2. 标题/文件名里的 `lesson-NN` 或「第N讲」命中课时 order_index：课时 +3
3. 标题/文件名包含课时标题（规范化后 ≥4 字符）：课时 +2
4. 章节名命中课时标题：课时 +1；章节名「第N讲」命中 order_index：课时 +1

同分时取创建更早的课程（查询序稳定），同分多课程降置信度并标 ambiguous。
跨学科一律不归属：课程与资料的 subject 必须一致；资料无学科则不推断。
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Chapter, Course, CourseLesson, Document

MAX_BATCH = 50
_NORMALIZE = re.compile(r"[\s\-_·:：,，.。、/\\|（）()【】\[\]「」『』\"'`]+")
_LESSON_TOKEN = re.compile(r"lesson[-_ ]?0*([0-9]{1,4})(?![0-9])", re.I)
_CHINESE_LESSON = re.compile(r"第\s*([0-9零〇一二三四五六七八九十两]+)\s*讲")
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3,
              "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _normalize(value: str | None) -> str:
    return _NORMALIZE.sub("", (value or "").casefold())


def _number(value: str | None) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    if value.isdecimal():
        return int(value) if len(value) <= 4 else None
    if value == "十":
        return 10
    if "十" in value:
        tens, _, ones = value.partition("十")
        tens_value = _CN_DIGITS.get(tens, 1) if tens else 1
        ones_value = _CN_DIGITS.get(ones, 0) if ones else 0
        total = tens_value * 10 + ones_value
        return total if 1 <= total <= 99 else None
    return _CN_DIGITS.get(value)


def lesson_number(text: str | None) -> int | None:
    """从文本提取讲次编号：`lesson-02` 或「第2讲」；「第二章」不算讲次。"""
    value = text or ""
    match = _LESSON_TOKEN.search(value)
    if match:
        return int(match.group(1))
    match = _CHINESE_LESSON.search(value)
    return _number(match.group(1)) if match else None


def chapter_lesson(name: str | None) -> tuple[int | None, str | None]:
    """章节名 →（讲次编号, 讲次标题）；只认「第N讲」，不把「第N章」当讲次。"""
    match = _CHINESE_LESSON.search(name or "")
    if not match:
        return None, None
    return _number(match.group(1)), (name[match.end():] or "").strip() or None


def _lesson_evidence(title_text: str, chapter_text: str, marker: int | None,
                     lesson: CourseLesson) -> tuple[int, str | None]:
    """单个课时与资料的证据强度；用于同课程内选课时。"""
    score, reason = 0, None
    if marker is not None and lesson.order_index == marker:
        score, reason = 3, "lesson_marker"
    lesson_title = _normalize(lesson.title)
    if len(lesson_title) >= 4 and lesson_title in _normalize(title_text):
        if score < 2:
            score, reason = 2, "title_match"
    chapter_number, chapter_title = chapter_lesson(chapter_text)
    if chapter_number is not None and chapter_number == lesson.order_index:
        if score < 1:
            score, reason = 1, "chapter_marker"
    if len(lesson_title) >= 4 and lesson_title in _normalize(chapter_title or chapter_text):
        if score < 1:
            score, reason = 1, "chapter_match"
    return score, reason


def _best_lesson(title_text: str, chapter_text: str, marker: int | None,
                 lessons: list[CourseLesson]) -> tuple[CourseLesson | None, int, str | None]:
    best, best_score, best_reason = None, 0, None
    # lessons 已按 (order_index, id) 排序；只在更高分时替换，同分保留靠前课时。
    for lesson in lessons:
        score, reason = _lesson_evidence(title_text, chapter_text, marker, lesson)
        if score > best_score:
            best, best_score, best_reason = lesson, score, reason
    return best, best_score, best_reason


def _source_hit(document: Document, course: Course) -> bool:
    return document.id in {str(item) for item in (course.source_document_ids or [])}


def _confidence(source_hit: bool, lesson: CourseLesson | None, reason: str | None,
                ambiguous: bool) -> float:
    if source_hit:
        base = 0.95 if lesson is not None else 0.85
    elif reason == "lesson_marker":
        base = 0.7
    elif reason in {"title_match", "chapter_marker", "chapter_match"}:
        base = 0.6
    else:
        base = 0.45
    if lesson is None:
        base -= 0.05
    if ambiguous:
        base -= 0.2
    return round(max(0.2, base), 2)


def scope_of(document: Document, courses: list[Course],
             lessons_by_course: dict[str, list[CourseLesson]],
             chapters: dict[str, Chapter], *, recommend: bool = False) -> dict:
    """单份资料的归属；无法判定返回 None 字段 + reason。"""
    chapter = chapters.get(document.chapter_id) if document.chapter_id else None
    chapter_text = chapter.name if chapter is not None and chapter.subject_id == document.subject_id else ""
    title_text = " ".join(filter(None, [document.title, document.filename]))
    marker = lesson_number(title_text)
    if document.subject_id is None:
        return _result(document.id, None, None, 0.0, "no_subject")
    scoped = [course for course in courses if course.subject_id == document.subject_id]
    candidates = []
    for course in scoped:
        lesson, lesson_score, lesson_reason = _best_lesson(
            title_text, chapter_text, marker, lessons_by_course.get(course.id, []))
        source = _source_hit(document, course)
        course_title = _normalize(course.title)
        title_hit = recommend and len(course_title) >= 2 and course_title in _normalize(title_text)
        if not source and not lesson_score and not title_hit:
            continue
        score = (6 if source else 0) + lesson_score + (2 if title_hit else 0)
        candidates.append((score, course, lesson, lesson_reason or ("course_title" if title_hit else None), source))
    if not candidates:
        mismatched = any(course.subject_id != document.subject_id
                         and _source_hit(document, course) for course in courses)
        return _result(document.id, None, None, 0.0,
                       "subject_mismatch" if mismatched else "unidentified")
    candidates.sort(key=lambda item: -item[0])  # 稳定排序：同分保留课程创建顺序
    score, course, lesson, lesson_reason, source = candidates[0]
    ambiguous = sum(1 for item in candidates if item[0] == score) > 1
    reason = "ambiguous" if ambiguous else (
        "course_source" if source else (lesson_reason or "unidentified"))
    result = _result(document.id, course.id, lesson.id if lesson is not None else None,
                     _confidence(source, lesson, lesson_reason, ambiguous), reason)
    if recommend:
        result.update(course_title=course.title, lesson_title=lesson.title if lesson else None)
    return result


def scopes_for_documents(db: Session, user_id: str, documents: list[Document], *,
                         subject_id: str | None = None, recommend: bool = False) -> list[dict]:
    if not documents:
        return []
    courses = select(Course).where(Course.user_id == user_id)
    if subject_id is not None:
        courses = courses.where(Course.subject_id == subject_id)
    course_rows = list(db.scalars(courses.order_by(Course.created_at, Course.id)))
    lessons_by_course: dict[str, list[CourseLesson]] = {}
    if course_rows:
        for lesson in db.scalars(select(CourseLesson).where(
                CourseLesson.course_id.in_([course.id for course in course_rows]),
                CourseLesson.user_id == user_id,
        ).order_by(CourseLesson.order_index, CourseLesson.id)):
            lessons_by_course.setdefault(lesson.course_id, []).append(lesson)
    chapter_ids = {document.chapter_id for document in documents if document.chapter_id}
    chapters = {row.id: row for row in db.scalars(select(Chapter).where(
        Chapter.id.in_(chapter_ids), Chapter.user_id == user_id))} if chapter_ids else {}
    return [scope_of(doc, course_rows, lessons_by_course, chapters, recommend=recommend) for doc in documents]


def _result(document_id: str, course_id: str | None, lesson_id: str | None,
            confidence: float, reason: str) -> dict:
    return {"document_id": document_id, "course_id": course_id,
            "lesson_id": lesson_id, "confidence": confidence, "reason": reason}


def resolve_scopes(db: Session, user_id: str, *, subject_id: str | None = None,
                   limit: int = MAX_BATCH, visible_only: bool = False) -> list[dict]:
    """批量解析资料归属；固定 4 条查询（资料/课程/课时/章节），与文档数无关。"""
    limit = max(1, min(int(limit), MAX_BATCH))
    document_query = select(Document).where(Document.user_id == user_id)
    if subject_id is not None:
        document_query = document_query.where(Document.subject_id == subject_id)
    if visible_only:
        document_query = document_query.where(Document.superseded_by.is_(None))
    documents = list(db.scalars(
        document_query.order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)))
    return scopes_for_documents(db, user_id, documents, subject_id=subject_id)


__all__ = ["MAX_BATCH", "lesson_number", "chapter_lesson", "scope_of", "resolve_scopes"]
