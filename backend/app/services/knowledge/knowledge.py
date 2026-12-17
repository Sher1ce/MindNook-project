import re
import string
import unicodedata
from datetime import timezone
from difflib import SequenceMatcher
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import object_session

from ...models import (
    Document, KnowledgeEvidence, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion,
    Question, ReviewItem, Subject, now,
)
from ...schemas import KnowledgePointDetail, KnowledgePointOut, KnowledgePointRef
from ...schemas.knowledge import KnowledgePointMember, ManagedKnowledgePoint
from ..platform.concurrency import atomic_update
from .knowledge_prerequisites import rehang_prerequisites


def normalized_name(name: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", name).casefold()
                   if not char.isspace() and char not in string.punctuation
                   and not unicodedata.category(char).startswith("P"))


def similar_names(left: str, right: str) -> bool:
    left, right = normalized_name(left), normalized_name(right)
    if left == right:
        return bool(left)
    # 中文连接词不参与相似度，减少共同句式对短名称的影响。
    left, right = left.replace("的", ""), right.replace("的", "")
    # 编号、年份、阶数等数值不同的知识点应分别保留。
    if re.findall(r"\d+", left) != re.findall(r"\d+", right):
        return False
    return bool(left and right) and max(
        SequenceMatcher(None, left, right, autojunk=False).ratio(),
        SequenceMatcher(None, right, left, autojunk=False).ratio(),
    ) >= 0.85


def point_groups(points):
    """按用户、学科及名称聚合，最早创建的知识点作为稳定入口。"""
    groups = []
    for kp in sorted(points, key=lambda point: (point.created_at, point.id)):
        matches = [group for group in groups
                   if (group[0].user_id, group[0].subject_id) == (kp.user_id, kp.subject_id)
                   and any(similar_names(kp.name, member.name) for member in group)]
        if not matches:
            groups.append([kp])
            continue
        matches[0].append(kp)
        for group in matches[1:]:
            matches[0].extend(group)
            groups.remove(group)
    return groups


def merged_view(group):
    values = {column.key: getattr(group[0], column.key) for column in KnowledgePoint.__table__.columns}
    for field in ("summary", "detail"):
        values[field] = max((getattr(kp, field) for kp in group), key=len)
    for field in ("wrong_count", "review_count", "review_correct"):
        values[field] = sum(getattr(kp, field) for kp in group)
    values["importance"] = max(kp.importance for kp in group)
    values["last_activity_at"] = max(kp.last_activity_at for kp in group)
    return SimpleNamespace(**values)


def normalized_stem(stem):
    # 保留数学运算符和括号，避免把 x+1 / x-1 等不同题目合并。
    return "".join(char for char in unicodedata.normalize("NFKC", stem).casefold()
                   if not char.isspace() and (char in "+-*/^=<>()[].{}|_%"
                   or not unicodedata.category(char).startswith("P")))


def mastery_of(kp) -> float:
    """Deprecated legacy cache/display formula; never use for mastery decisions."""
    score = (50 - min(60, 15 * (kp.wrong_count or 0))
             + min(50, 10 * (kp.review_correct or 0))
             - min(50, 10 * ((kp.review_count or 0) - (kp.review_correct or 0))))
    activity = kp.last_activity_at
    if activity is not None:
        if activity.tzinfo is not None:
            activity = activity.astimezone(timezone.utc).replace(tzinfo=None)
        elapsed = (now() - activity).total_seconds()
        if elapsed > 7 * 86400:
            # 四个周期之后已到衰减下限，无须计算更大的幂。
            score *= max(0.7, 0.9 ** min(4, int(elapsed // (7 * 86400))))
    return round(max(0.0, min(100.0, score)), 1)


def touch(kp, *, wrong: bool | None = None, correct: bool | None = None):
    """wrong 标记测验错误；correct 标记复习结果，复习失败只扣复习分。"""
    if (wrong is None) == (correct is None):
        raise ValueError("应指定一次测验错误或复习结果")
    increments = {"wrong_count": 1} if wrong is True else {
        "review_count": 1, "review_correct": int(correct if correct is not None else True),
    }
    activity = now()
    state = SimpleNamespace(**{field: (getattr(kp, field) or 0) + increments.get(field, 0)
                               for field in ("wrong_count", "review_count", "review_correct")},
                            last_activity_at=activity)
    db = object_session(kp) if hasattr(kp, "_sa_instance_state") else None
    if db is not None and kp.id is not None:
        atomic_update(db, kp, {"last_activity_at": activity, "mastery": mastery_of(state)}, increments)
    else:
        for field in increments:
            setattr(kp, field, getattr(state, field))
        kp.last_activity_at = activity
        kp.mastery = mastery_of(state)


def _link(kp, identifier: str, model, target, field: str):
    db = object_session(kp)
    if db is None:
        raise ValueError("知识点必须属于数据库会话")
    db.flush()
    record = db.get(target, identifier)
    if record is None or record.user_id != kp.user_id:
        raise HTTPException(404, "未找到指定关联记录")
    exists = db.scalar(select(model.id).where(
        model.knowledge_point_id == kp.id, getattr(model, field) == identifier
    ))
    if exists is None:
        db.add(model(knowledge_point_id=kp.id, **{field: identifier}))
        db.flush()


def link_document(kp, document_id):
    _link(kp, document_id, KnowledgePointDocument, Document, "document_id")


def link_question(kp, question_id):
    _link(kp, question_id, KnowledgePointQuestion, Question, "question_id")
    from ..wisdom.wisdom_spine import bind
    db = object_session(kp)
    bind(db, kp, db.get(Question, question_id))


def upsert_points(db, user_id, subject_id, document_id, items) -> list[KnowledgePoint]:
    # SQLite 写锁覆盖查询和创建，即使学科中还没有知识点也能串行判重。
    db.execute(update(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == subject_id,
    ).values(version=KnowledgePoint.version, updated_at=KnowledgePoint.updated_at)
        .execution_options(synchronize_session=False))
    existing = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == subject_id
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    involved = {}
    for item in items:
        name = item["name"].strip()
        key = normalized_name(name)
        if not key:
            raise HTTPException(422, "知识点名称不能为空或只有标点")
        matches = [kp for kp in existing if similar_names(kp.name, name)]
        kp = matches[0] if matches else None
        for duplicate in matches[1:]:
            merge_points(db, duplicate, kp)
            existing.remove(duplicate)
            involved.pop(duplicate.id, None)
        if kp is None:
            kp = KnowledgePoint(user_id=user_id, subject_id=subject_id, name=name,
                                summary=item.get("summary", ""), detail=item.get("detail", ""),
                                importance=item.get("importance", 3))
            db.add(kp)
            db.flush()
            existing.append(kp)
        else:
            for field in ("summary", "detail"):
                if len(item.get(field, "")) > len(getattr(kp, field)):
                    setattr(kp, field, item[field])
            kp.importance = max(kp.importance, item.get("importance", 3))
        if document_id is not None:
            link_document(kp, document_id)
        involved[kp.id] = kp
    return sorted(involved.values(), key=lambda kp: (kp.created_at, kp.id))


def points_for_question(db, question) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).join(KnowledgePointQuestion).where(
        KnowledgePointQuestion.question_id == question.id,
        KnowledgePoint.user_id == question.user_id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)))


def question_refs(db, question):
    return [KnowledgePointRef.model_validate(kp) for kp in points_for_question(db, question)]


def points_for_document(db, document) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).join(KnowledgePointDocument).where(
        KnowledgePointDocument.document_id == document.id,
        KnowledgePoint.user_id == document.user_id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)))


def point_out(db, kp) -> KnowledgePointOut:
    return points_out(db, [kp])[0]


def points_out(db, points) -> list[KnowledgePointOut]:
    if not points:
        return []
    identifiers = [kp.id for kp in points]
    user_id = points[0].user_id
    documents = {identifier: [] for identifier in identifiers}
    chapters = {identifier: set() for identifier in identifiers}
    for identifier, document_id, chapter_id in db.execute(select(
        KnowledgePointDocument.knowledge_point_id, Document.id, Document.chapter_id,
    ).join(Document, Document.id == KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id.in_(identifiers), Document.user_id == user_id,
    ).order_by(Document.created_at, Document.id)):
        documents[identifier].append(document_id)
        if chapter_id is not None:
            chapters[identifier].add(chapter_id)
    for identifier, chapter_id in db.execute(select(
        KnowledgePointQuestion.knowledge_point_id, func.coalesce(Question.chapter_id, Document.chapter_id),
    ).join(Question, Question.id == KnowledgePointQuestion.question_id).outerjoin(
        Document, (Document.id == Question.source_document_id) & (Document.user_id == user_id),
    ).where(KnowledgePointQuestion.knowledge_point_id.in_(identifiers), Question.user_id == user_id)):
        if chapter_id is not None:
            chapters[identifier].add(chapter_id)
    # Keep evidence counts in the existing subject-metadata query, avoiding an
    # additional round trip for every list request. The point/user index covers
    # the correlated count, including points without a subject or any evidence.
    evidence_count = select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == user_id,
        KnowledgeEvidence.knowledge_point_id == KnowledgePoint.id,
    ).correlate(KnowledgePoint).scalar_subquery()
    metadata = {identifier: (subject_name, count) for identifier, subject_name, count in db.execute(
        select(KnowledgePoint.id, Subject.name, evidence_count).outerjoin(Subject,
            (Subject.id == KnowledgePoint.subject_id) & (Subject.user_id == user_id),
        ).where(KnowledgePoint.id.in_(identifiers), KnowledgePoint.user_id == user_id)
    )}
    return [KnowledgePointOut(
        **{field: getattr(kp, field) for field in KnowledgePointOut.model_fields
           if field not in {"mastery", "subject_name", "document_ids", "chapter_ids", "evidence_count"}},
        evidence_count=metadata[kp.id][1],
        mastery=mastery_of(kp), document_ids=documents[kp.id], chapter_ids=sorted(chapters[kp.id]),  # Legacy display.
        subject_name=metadata[kp.id][0],
    ) for kp in points]


def grouped_points_out(db, groups):
    """只聚合展示，GET 请求不修改存量数据。"""
    from .knowledge_evidence import calculate_understanding, evidence_for_points

    serialized = {item.id: item for item in points_out(db, [kp for group in groups for kp in group])}
    duplicate_points = [kp for group in groups if len(group) > 1 for kp in group]
    evidence = evidence_for_points(db, duplicate_points)
    result = []
    for group in groups:
        view = merged_view(group)
        group_rows = [row for row in evidence if row.knowledge_point_id in {kp.id for kp in group}]
        explained_at = max((kp.explained_at for kp in group if kp.explained_at), default=None)
        calculated = calculate_understanding(group_rows, explained_at) if len(group) > 1 else None
        result.append(ManagedKnowledgePoint(**{
            **serialized[view.id].model_dump(),
            **{field: getattr(view, field) for field in (
                "summary", "detail", "importance", "wrong_count", "review_count", "review_correct", "last_activity_at",
            )},
            "mastery": mastery_of(view),  # Legacy display only; group status is evidence-derived.
            "understanding_status": calculated["understanding_status"] if calculated else view.understanding_status,
            "evidence_count": calculated["evidence_count"] if calculated else serialized[view.id].evidence_count,
            "calibrated": all(kp.calibrated for kp in group) and (calculated["calibrated"] if calculated else True),
            "explained_at": explained_at,
            "document_ids": sorted({identifier for kp in group for identifier in serialized[kp.id].document_ids}),
            "chapter_ids": sorted({identifier for kp in group for identifier in serialized[kp.id].chapter_ids}),
            "grouped_records": [KnowledgePointMember(id=kp.id, name=kp.name) for kp in group] if len(group) > 1 else [],
        }))
    return result


def grouped_progress(db, points):
    """Expose one progress record per visible point, including all grouped IDs."""
    groups = point_groups(points)
    combined = iter(grouped_points_out(db, [group for group in groups if len(group) > 1]))
    for group in groups:
        yield (group[0] if len(group) == 1 else next(combined)), [point.id for point in group]


def delete_points(db, user_id: str, point_ids: list[str]) -> None:
    identifiers = set(point_ids)
    points = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.id.in_(identifiers),
    )).all()
    if len(points) != len(identifiers):
        raise HTTPException(404, "部分知识点已不存在，请刷新列表后重试。")
    for point in points:
        db.delete(point)


def point_detail(db, kp) -> KnowledgePointDetail:
    candidates = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == kp.user_id, KnowledgePoint.subject_id == kp.subject_id,
    )).all()
    group = next(group for group in point_groups(candidates) if kp in group)
    identifiers = [point.id for point in group]
    documents = db.scalars(select(Document).join(KnowledgePointDocument).where(
        KnowledgePointDocument.knowledge_point_id.in_(identifiers), Document.user_id == kp.user_id
    ).distinct().order_by(Document.created_at, Document.id)).all()
    questions = db.execute(select(Question, ReviewItem.wrong_count).join(
        KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id
    ).outerjoin(ReviewItem, (ReviewItem.question_id == Question.id)
                & (ReviewItem.user_id == kp.user_id)).where(
        KnowledgePointQuestion.knowledge_point_id.in_(identifiers), Question.user_id == kp.user_id
    ).order_by(Question.id)).all()
    unique_questions = {}
    for q, wrong in questions:
        key = normalized_stem(q.stem)
        if key not in unique_questions or (wrong or 0) > unique_questions[key][1]:
            unique_questions[key] = (q, wrong or 0)
    return KnowledgePointDetail(
        **grouped_points_out(db, [group])[0].model_dump(),
        documents=[{"id": doc.id, "title": doc.title} for doc in documents],
        questions=[{"id": q.id, "stem": q.stem, "type": q.type, "wrong_count": wrong or 0}
                   for q, wrong in unique_questions.values()],
    )


def merge_points(db, source, target):
    """PATCH 改名/换学科撞名时保留所有关联及历史计数。"""
    if source.id == target.id:
        return target
    if source.user_id != target.user_id or source.subject_id != target.subject_id:
        raise ValueError("只能合并同一用户、同一学科的知识点")
    rehang_prerequisites(db, source.id, target.id, target.user_id)
    for field in ("summary", "detail"):
        if len(getattr(source, field)) > len(getattr(target, field)):
            setattr(target, field, getattr(source, field))
    target.importance = max(source.importance, target.importance)
    for field in ("wrong_count", "review_count", "review_correct"):
        setattr(target, field, getattr(target, field) + getattr(source, field))
    target.last_activity_at = max(source.last_activity_at, target.last_activity_at)
    target.mastery = mastery_of(target)
    for doc in points_document_ids(db, source):
        link_document(target, doc)
    for question_id in db.scalars(select(KnowledgePointQuestion.question_id).where(
        KnowledgePointQuestion.knowledge_point_id == source.id
    )).all():
        link_question(target, question_id)
    evidence = db.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == source.id,
        KnowledgeEvidence.user_id == target.user_id,
    )).all()
    for row in evidence:
        duplicate = db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.knowledge_point_id == target.id, KnowledgeEvidence.user_id == target.user_id,
            KnowledgeEvidence.dedupe_key == row.dedupe_key)) if row.dedupe_key else None
        if duplicate is not None:
            db.delete(row)
        else:
            row.knowledge_point_id = target.id
        db.flush()
    target.explained_at = max((t for t in (source.explained_at, target.explained_at) if t), default=None)
    if source.legacy_understanding_status not in {None, "未接触", "没接触过"}:
        if target.legacy_understanding_status in {None, "未接触", "没接触过"}:
            target.legacy_understanding_status = source.legacy_understanding_status
    db.delete(source)
    db.flush()
    from .knowledge_evidence import recompute_understanding
    recompute_understanding(db, target)
    return target


def points_document_ids(db, kp):
    return db.scalars(select(KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id == kp.id
    )).all()


def record_quiz_errors(db, questions, user_id, *, subject_id=None):
    if not questions:
        return
    counts = select(KnowledgePointQuestion.knowledge_point_id, func.count().label("total")).where(
        KnowledgePointQuestion.question_id.in_([question.id for question in questions]),
    ).group_by(KnowledgePointQuestion.knowledge_point_id).cte("wrong_knowledge_counts")
    delta = select(counts.c.total).where(
        counts.c.knowledge_point_id == KnowledgePoint.id,
    ).scalar_subquery()
    wrong = KnowledgePoint.wrong_count + delta
    mastery = func.max(0, func.min(100, 50 - func.min(60, 15 * wrong)
        + func.min(50, 10 * KnowledgePoint.review_correct)
        - func.min(50, 10 * (KnowledgePoint.review_count - KnowledgePoint.review_correct))))
    statement = update(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id,
        KnowledgePoint.id.in_(select(counts.c.knowledge_point_id)),
    )
    if subject_id is not None:
        statement = statement.where(KnowledgePoint.subject_id == subject_id)
    db.execute(statement.values(wrong_count=wrong, version=KnowledgePoint.version + 1,
             last_activity_at=now(), mastery=mastery).execution_options(synchronize_session=False))


def bind_generated_question(db, question):
    """Only attribute a generated item to a unique source-supported point."""
    doc = db.get(Document, question.source_document_id)
    if not doc or doc.user_id != question.user_id or not doc.subject_id:
        return
    candidates = [p for p in points_for_document(db, doc) if p.subject_id == doc.subject_id]
    if len(candidates) != 1:
        text = normalized_name(question.stem + " " + (question.source_quote or ""))
        candidates = [p for p in candidates if normalized_name(p.name) in text]
    if len(candidates) == 1:
        link_question(candidates[0], question.id)
