import re
from datetime import datetime, timedelta, date, timezone
from fastapi import HTTPException
from sqlalchemy import select, or_, func
from ..models import (
    ChatMessage,
    KnowledgePoint,
    Course,
    Chunk,
    LearnerProfile,
    Subject,
    CourseSpecDraft,
    KnowledgeEvidence,
    Question,
    KnowledgePointQuestion,
    AiNote,
)
from ..models.base import now
from ..models.domain_automation import (
    LearningSignal,
    TeachingSuggestion,
    AutomationEvent,
    ExamPolicyOverride,
    RetestTask,
)
from ..schemas.course_spec import CourseSpecInput
from .platform.auth_context import current_user_id


def owned(db, model, key):
    row = db.get(model, key)
    if not row or row.user_id != current_user_id():
        raise HTTPException(404, "记录不存在")
    return row


def emit(db, row, kind):
    db.flush()
    db.add(AutomationEvent(user_id=row.user_id, kind=kind, payload={"id": row.id}))


def learning(db, session, limit=100):
    q = (
        select(ChatMessage)
        .filter_by(user_id=session.user_id, session_id=session.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
    )
    rows = list(reversed(list(db.scalars(q))))
    turns = [
        (a, b)
        for a, b in zip(rows, rows[1:])
        if a.role == "user"
        and b.role == "assistant"
        and a.content.strip()
        and b.content.strip()
        and re.search(
            r"学习|求|题|为什么|解释|公式|定义|如何|不懂|不会|讲|推导|计算|证明|解法|怎么|步骤|定理|[=+×÷∫]|[0-9]|\?|？",
            a.content,
        )
        and not re.fullmatch(
            r"(你好|谢谢|好的|再见|哈哈|ok|嗯)[！!。 ]*", a.content.strip(), re.I
        )
    ]
    return turns


def point_for(db, session, turns):
    q = select(KnowledgePoint).filter_by(user_id=session.user_id)
    if session.subject_id:
        q = q.filter_by(subject_id=session.subject_id)
    points = list(db.scalars(q.order_by(func.length(KnowledgePoint.name).desc())))
    for a, b in reversed(turns):
        for p in points:
            if p.subject_id and p.name and p.name in a.content:
                return p


def observe(db, session, user):
    if not re.search(
        "不懂|不会|不明白|没懂|解释|为什么|怎么做|求助|讲讲", user.content
    ):
        return
    turns = learning(db, session)[-8:]
    if not turns or turns[-1][0].id != user.id:
        return
    p = point_for(db, session, turns)
    if not p:
        return
    uid = session.user_id
    q = select(LearningSignal).filter_by(
        user_id=uid, session_id=session.id, point_id=p.id
    )
    ids = [a.id for a, b in turns]
    rows = list(
        db.scalars(
            q.where(
                or_(
                    LearningSignal.message_id.in_(ids),
                    LearningSignal.created_at >= now() - timedelta(minutes=30),
                )
            )
        )
    )
    previous = {r.message_id for r in rows}
    if user.id in previous or (
        len(turns) > 1
        and re.sub(r"\W", "", turns[-2][0].content) == re.sub(r"\W", "", user.content)
    ):
        return
    kind = "help"
    if len(turns) > 1 and re.search("答错|不正确|回答错误", turns[-2][1].content):
        kind = "wrong"
    db.add(
        LearningSignal(
            user_id=uid,
            session_id=session.id,
            point_id=p.id,
            message_id=user.id,
            kind=kind,
        )
    )
    if len(rows) < 2 and not (kind == "wrong" and any(r.kind == "wrong" for r in rows)):
        return
    if db.scalar(
        select(TeachingSuggestion.id)
        .filter_by(user_id=uid, kind="micro_course")
        .where(
            or_(
                TeachingSuggestion.session_id == session.id,
                (TeachingSuggestion.point_id == p.id)
                & or_(
                    TeachingSuggestion.created_at >= now() - timedelta(days=1),
                    TeachingSuggestion.dismissed_at >= now() - timedelta(days=7),
                ),
            )
        )
    ):
        return
    row = TeachingSuggestion(
        user_id=uid,
        session_id=session.id,
        kind="micro_course",
        point_id=p.id,
        subject_id=p.subject_id,
        title=p.name,
    )
    db.add(row)
    row.assistant_id = turns[-1][1].id
    emit(db, row, "micro_course")
    return row


def message_proposal(db, session):
    row = db.scalar(
        select(TeachingSuggestion).filter_by(
            user_id=session.user_id,
            session_id=session.id,
            kind="micro_course",
            status="pending",
        )
    )
    return (
        {row.assistant_id: dict(id=row.id, title=row.title, kind=row.kind)}
        if row
        else {}
    )


def chapter(db, doc):
    if (
        doc.status != "ready"
        or doc.source_type in ("photo", "image")
        or doc.doc_role in ("paper", "exam")
        or re.search("试卷|试题", doc.title)
    ):
        return
    if db.scalar(
        select(TeachingSuggestion.id).filter_by(user_id=doc.user_id, document_id=doc.id)
    ):
        return
    chunks = list(
        db.scalars(select(Chunk).filter_by(user_id=doc.user_id, document_id=doc.id))
    )
    body = "\n".join(c.text for c in chunks)
    headings = {c.heading for c in chunks if c.heading}
    headings.update(re.findall(r"(?m)^(?:#{2,4} |\d+\.\d+|第.{1,4}节).+", body))
    if (
        len(headings) < 2
        or len(body) < 800
        or not re.search("定义|例题|小结|学习目标|定理|概念", body)
    ):
        return
    if any(
        doc.id in ids
        for ids in db.scalars(
            select(Course.source_document_ids).filter_by(user_id=doc.user_id)
        )
    ):
        return
    row = TeachingSuggestion(
        user_id=doc.user_id,
        document_id=doc.id,
        subject_id=doc.subject_id,
        title=doc.title[:200],
        kind="chapter_course",
    )
    db.add(row)
    emit(db, row, row.kind)
    return row


def accept(db, row):
    from .teaching.course_spec_drafts import prepare

    if row.status == "dismissed":
        raise HTTPException(409, "已忽略")
    if not row.draft_id:
        docs = [row.document_id] if row.document_id else []
        micro = row.kind == "micro_course"
        preferences = (
            CourseSpecInput(pace="custom", target_lessons=1, duration_minutes=15)
            if micro
            else CourseSpecInput()
        )
        key = prepare(
            db,
            session_id=row.session_id,
            turn_key=row.id,
            title=row.title,
            goal=row.title,
            subject_id=row.subject_id,
            document_ids=docs,
            allowed_ids=docs,
            preferences=preferences,
        )
        row.draft_id = key
        row.status = "accepted"
        owned(db, CourseSpecDraft, key).duration_minutes = preferences.duration_minutes
        emit(db, row, "accepted")
        db.commit()
    return dict(
        suggestion=row,
        draft_id=row.draft_id,
        course_id=owned(db, CourseSpecDraft, row.draft_id).course_id,
        lesson_id=None,
        route="/courses",
        job_id=None,
    )


def policy(db, sid, mode=None, count=0):
    uid = current_user_id()
    if sid:
        owned(db, Subject, sid)
    row = db.scalar(
        select(ExamPolicyOverride).filter_by(user_id=uid, subject_id=sid or "")
    )
    if not mode and not row and sid:
        row = db.scalar(
            select(ExamPolicyOverride).filter_by(user_id=uid, subject_id="")
        )
    if mode:
        if not row:
            row = ExamPolicyOverride(user_id=uid, subject_id=sid or "", mode=mode)
            db.add(row)
        else:
            row.mode = mode
            row.version += 1
        db.flush()
    mode = row.mode if row else "auto"
    exam = getattr(db.get(LearnerProfile, uid), "exam_date", None)
    try:
        left = (
            date.fromisoformat(exam) - datetime.now(timezone(timedelta(hours=8))).date()
        ).days
    except (ValueError, TypeError):
        left = None
    active = mode in ("exam", "sprint", "exam_sprint") or (
        mode == "auto" and left is not None and 0 <= left <= 7
    )
    return dict(
        mode=mode,
        effective_mode="exam" if active else "normal",
        subject_id=sid,
        exam_date=exam,
        days_left=left,
        weakness_count=count,
        reason_code="manual" if mode != "auto" else "exam_near" if active else "normal",
        reason_label="考前优先复习" if active else "常规学习",
        can_restore_normal=active,
        version=row.version if row else 0,
    )


def correction(db, state):
    if not state.question_id:
        return
    for task in db.scalars(
        select(RetestTask).filter_by(
            user_id=state.user_id, question_id=state.question_id
        )
    ):
        task.due_at = state.corrected_at.replace(tzinfo=None) + timedelta(hours=24)
        task.variant_id = None
        task.status = "scheduled"
        emit(db, task, "retest_scheduled")


def exposed(db, uid, key):
    from ..models import LearningEvent

    return (
        db.scalar(
            select(LearningEvent.id).where(
                LearningEvent.user_id == uid,
                LearningEvent.detail["event_type"].as_string() == "answer_revealed",
                LearningEvent.detail["question_id"].as_string() == key,
            )
        )
        is not None
    )


def active_retest(db, p, q):
    task = db.scalar(
        select(RetestTask).filter_by(
            user_id=p.user_id, point_id=p.id, variant_id=q.id, status="started"
        )
    )
    if (
        not task
        or task.due_at > now()
        or task.question_id == q.id
        or exposed(db, p.user_id, q.id)
    ):
        return None
    if db.scalar(
        select(KnowledgeEvidence.id).filter_by(user_id=p.user_id, question_id=q.id)
    ):
        return None
    return task


def track(db, p, q, source, correct, independent, detail, *, verified=None):
    if (
        source not in ("quiz", "photo", "review", "variant")
        or detail.get("promotion_eligible") is False
    ):
        return
    query = select(RetestTask).filter_by(user_id=p.user_id, point_id=p.id)
    task = db.scalar(query.filter_by(question_id=q.id))
    if correct is False:
        if not task:
            task = RetestTask(user_id=p.user_id, point_id=p.id, question_id=q.id)
            db.add(task)
        task.status = "waiting_correction"
        task.due_at = task.variant_id = None
        emit(db, task, "retest_created")
    elif (
        correct is True and independent and task and task.status == "waiting_correction"
    ):
        task.due_at = now() + timedelta(hours=24)
        task.status = "scheduled"
        emit(db, task, "retest_scheduled")
        q.auto_retest_scheduled = dict(
            task_id=task.id, due_at=task.due_at.isoformat() + "Z"
        )
    for t in db.scalars(query.filter_by(variant_id=q.id, status="started")):
        if correct is True and independent and t.due_at <= now() and verified is t:
            t.status = "passed"
            emit(db, t, "mastery_transition")
        else:
            t.status = "scheduled"
            t.variant_id = None


def start(db, t):
    if t.status not in ("scheduled", "started") or t.due_at > now():
        raise HTTPException(409, "尚未到期")
    original = owned(db, Question, t.question_id)
    query = (
        select(Question)
        .join(KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id)
        .where(
            KnowledgePointQuestion.knowledge_point_id == t.point_id,
            Question.user_id == t.user_id,
            Question.type == original.type,
            Question.stem != original.stem,
            Question.id.not_in(
                select(KnowledgeEvidence.question_id)
                .filter_by(user_id=t.user_id)
                .where(KnowledgeEvidence.question_id.is_not(None))
            ),
        )
    )
    if t.variant_id:
        query = query.where(Question.id == t.variant_id)
    from .wisdom.wisdom_spine import family
    from .review.review_metadata import public_options
    from ..models import ReviewItem, QuizAttempt

    fid = family(db, original)
    query = query.where(
        Question.quiz_id.not_in(
            select(QuizAttempt.quiz_id).filter_by(user_id=t.user_id)
        ),
        Question.id.not_in(
            select(RetestTask.variant_id).where(
                RetestTask.user_id == t.user_id,
                RetestTask.id != t.id,
                RetestTask.variant_id.is_not(None),
            )
        ),
    )
    q = next(
        (
            candidate
            for candidate in db.scalars(query)
            if family(db, candidate) == fid
            and re.sub(r"\s+", "", candidate.stem) != re.sub(r"\s+", "", original.stem)
            and not exposed(db, t.user_id, candidate.id)
        ),
        None,
    )
    if not q:
        raise HTTPException(409, "暂无独立新题")
    item = db.scalar(select(ReviewItem).filter_by(user_id=t.user_id, question_id=q.id))
    if not item:
        item = ReviewItem(
            user_id=t.user_id, question_id=q.id, wrong_count=0, due_at=now()
        )
        db.add(item)
    t.variant_id = q.id
    t.status = "started"
    db.commit()
    return dict(
        task_id=t.id,
        review_item_id=item.id,
        question_id=q.id,
        stem=q.stem,
        options=public_options(q.options),
        type=q.type,
    )


def dashboard(db, sid, count):
    uid = current_user_id()

    def rows(model, **values):
        query = select(model).filter_by(user_id=uid, **values)
        if model == RetestTask:
            query = query.where(model.due_at <= now())
        elif model == AiNote:
            query = (
                select(model.id, model.title)
                .filter_by(user_id=uid, status="draft")
                .where(model.scope_json["origin"].as_string() == "ai_draft")
            )
            return [dict(r) for r in db.execute(query).mappings()]
        return list(db.scalars(query))

    return dict(
        policy=policy(db, sid, count=count),
        suggestions=rows(TeachingSuggestion, status="pending"),
        due_retests=rows(RetestTask, status="scheduled"),
        draft_notes=rows(AiNote),
        event_cursor=db.scalar(
            select(func.max(AutomationEvent.id)).where(AutomationEvent.user_id == uid)
        )
        or 0,
    )
