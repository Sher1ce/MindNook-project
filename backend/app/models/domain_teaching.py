"""teaching: SQLAlchemy models; declarations preserved from models.py."""

from datetime import date, datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column
from ..services.platform.auth_context import current_user_id
from .base import Base, Created, Identity, Owned, new_id, now

__all__ = ['Quiz', 'Question', 'QuestionVariant', 'QuizAttempt', 'AnswerCorrection', 'WritingTask', 'WritingSubmission', 'Course', 'CourseSpecDraft', 'CourseLesson', 'ASSISTANT_STYLE_DEFAULT', 'SubjectAssistant', 'LectureBlock', 'BlockAttempt', 'LessonPoint', 'DailyTaskCompletion', 'TeachingSession', 'SessionTurn', 'CourseDiscussion']


class Quiz(Identity, Owned, Created, Base):
    __tablename__ = "quizzes"
    title: Mapped[str] = mapped_column(Text)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    activity_kind: Mapped[str | None] = mapped_column(String(20))


class Question(Identity, Owned, Base):
    __tablename__ = "questions"
    chapter_id: Mapped[str | None] = mapped_column(ForeignKey("chapters.id", ondelete="SET NULL"), index=True)
    quiz_id: Mapped[str] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(30))
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text, default="")
    kp_analysis: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str | None] = mapped_column(String(20))
    source_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    source_quote: Mapped[str | None] = mapped_column(Text)


class QuestionVariant(Identity, Owned, Created, Base):
    __tablename__ = "question_variants"
    original_question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), unique=True)
    quiz_id: Mapped[str] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), unique=True)
    submitted: Mapped[bool] = mapped_column(Boolean, default=False)


class QuizAttempt(Identity, Owned, Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        Index("uq_exam_active_user", "user_id", unique=True,
              sqlite_where=text("status='in_progress' AND contract_version=1")),
        Index("uq_exam_start_key", "user_id", "start_key", unique=True),
        Index("ix_exam_expiry", "status", "deadline_at"),
    )
    quiz_id: Mapped[str] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[float | None] = mapped_column(Float)
    answers: Mapped[dict | None] = mapped_column(JSON)
    results: Mapped[list | None] = mapped_column(JSON)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, default=lambda: now())
    mode: Mapped[str] = mapped_column(String(20), default="normal", server_default="normal")
    time_limit_seconds: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    submitted_mode: Mapped[str | None] = mapped_column(String(20))
    timeout_unanswered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    draft_json: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    judging_token: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="submitted", server_default="submitted")
    contract_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    activity_kind: Mapped[str] = mapped_column(String(20), default="legacy", server_default="legacy")
    timing_choice: Mapped[str | None] = mapped_column(String(20))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime)
    draft_saved_at: Mapped[datetime | None] = mapped_column(DateTime)
    question_snapshot: Mapped[list | None] = mapped_column(JSON)
    grading_state: Mapped[str] = mapped_column(String(20), default="complete", server_default="complete")
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    revealed_at: Mapped[datetime | None] = mapped_column(DateTime)
    start_key: Mapped[str | None] = mapped_column(String(200))


class AnswerCorrection(Identity, Owned, Created, Base):
    __tablename__ = "answer_corrections"
    __table_args__ = (UniqueConstraint("user_id", "question_hash"),)
    question_hash: Mapped[str] = mapped_column(String(64))
    question_text: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), default="user")


class WritingTask(Identity, Owned, Created, Base):
    __tablename__ = "writing_tasks"
    type: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(10))
    prompt: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(String(10), default="zh2en")
    tips: Mapped[str] = mapped_column(Text, default="")
    reference: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10), default="ai")


class WritingSubmission(Identity, Owned, Created, Base):
    __tablename__ = "writing_submissions"
    task_id: Mapped[str | None] = mapped_column(
        ForeignKey("writing_tasks.id", ondelete="SET NULL"), index=True
    )
    type: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0)
    band: Mapped[str] = mapped_column(String(40), default="")
    report: Mapped[dict] = mapped_column(JSON, default=dict)


class Course(Identity, Owned, Created, Base):
    """S2 课程：来源资料 + 学习目标 → 可编辑的课时大纲。"""

    __tablename__ = "courses"
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (Index("uq_courses_user_request", "user_id", "request_id", unique=True),)
    request_id: Mapped[str | None] = mapped_column(String(200))
    stable_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": stable_version}
    engine_version: Mapped[int] = mapped_column(Integer, server_default="3")
    course_spec: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    generation_version: Mapped[int] = mapped_column(Integer, server_default="0")
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    source_document_ids: Mapped[list] = mapped_column(JSON, default=list)
    goal: Mapped[str | None] = mapped_column(Text)
    total_lessons: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    grounding_mode: Mapped[str] = mapped_column(String(30), default="grounded", server_default="grounded")
    bootstrap_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class CourseSpecDraft(Identity, Owned, Created, Base):
    __tablename__ = "course_spec_drafts"
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (Index("ix_course_spec_drafts_turn", "user_id", "session_id", "turn_key"),)

    session_id: Mapped[str | None] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    turn_key: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str] = mapped_column(String(36), default=new_id)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(String(500))
    subject_id: Mapped[str | None] = mapped_column(String(64))
    document_ids: Mapped[list] = mapped_column(JSON)
    allowed_document_ids: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    preferences: Mapped[dict] = mapped_column(JSON)
    confirmed_spec: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    confirmed_document_ids: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    claim_id: Mapped[str | None] = mapped_column(String(36))
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    course_id: Mapped[str | None] = mapped_column(String(36))


class CourseLesson(Identity, Owned, Created, Base):
    """课时；删除课程时由数据库外键级联删除，quiz 与知识点保留。"""

    __tablename__ = "course_lessons"
    __table_args__ = (Index("ix_course_lessons_generation", "gen_status", "gen_lease_expires_at", "order_index"),)
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(Text)
    objectives: Mapped[list] = mapped_column(JSON, default=list)
    content_md: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="not_started")
    quiz_id: Mapped[str | None] = mapped_column(ForeignKey("quizzes.id", ondelete="SET NULL"))
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=30)
    grounding_mode: Mapped[str] = mapped_column(String(30), default="grounded", server_default="grounded")
    exam_weight: Mapped[str | None] = mapped_column(String(20))
    question_types: Mapped[list] = mapped_column(JSON, default=list)
    attached_document_ids: Mapped[list] = mapped_column(JSON, default=list)
    gen_status: Mapped[str] = mapped_column(Text, server_default="ready")
    gen_error: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    gen_attempt: Mapped[int] = mapped_column(Integer, server_default="0")
    gen_lease_token: Mapped[str | None] = mapped_column(Text)
    gen_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    gen_plan: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    gen_checkpoint: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    gen_notice: Mapped[str | None] = mapped_column(Text)


# T40: default teaching style; missing JSON keys are filled by callers.
ASSISTANT_STYLE_DEFAULT = {
    "detail": "detailed",
    "answer_policy": "no_direct",
    "practice_mode": "interleaved",
}


class SubjectAssistant(Base):
    """学科助教人设卡片：人设 + 教法契约 + 风格，每个学科一行。"""

    __tablename__ = "subject_assistants"
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )
    persona: Mapped[str] = mapped_column(Text, default="")
    style: Mapped[dict] = mapped_column(JSON, default=lambda: dict(ASSISTANT_STYLE_DEFAULT))
    contract: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class LectureBlock(Base):
    """课时 content_md 切分出的讲义块；按课时整体生成，重复请求返回已有块。"""

    __tablename__ = "lecture_blocks"
    __table_args__ = (
        Index("uq_lecture_blocks_lesson_order", "lesson_id", "order_index", unique=True),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    course_id: Mapped[str] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[str] = mapped_column(
        ForeignKey("course_lessons.id", ondelete="CASCADE"), index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(Text, default="")
    block_kind: Mapped[str] = mapped_column(Text, default="legacy", server_default="legacy")
    content_md: Mapped[str] = mapped_column(Text, default="")
    # 主讲教练生成的讲解正文；与原始讲义 content_md 分开存放，重复请求直接复用。
    teaching_md: Mapped[str] = mapped_column(Text, default="", server_default="")
    questions: Mapped[list] = mapped_column(JSON, default=list)
    source_doc_ids: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), default="ready")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class BlockAttempt(Base):
    """讲义块作答原始记录；未批改时 correct 记 False，事件里 correct 留空。"""

    __tablename__ = "block_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    block_id: Mapped[str] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )
    question_id: Mapped[str | None] = mapped_column(String(36))
    answer: Mapped[str] = mapped_column(Text, default="")
    correct: Mapped[bool] = mapped_column(Boolean, default=False)
    used_hint: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class LessonPoint(Identity, Base):
    """课时 → 知识点映射；课程顺序解析的唯一结构化依据（T41 B2）。"""

    __tablename__ = "lesson_points"
    __table_args__ = (
        UniqueConstraint("lesson_id", "point_id"),
        Index("ix_lesson_points_lesson_order", "lesson_id", "order_index"),
    )
    lesson_id: Mapped[str] = mapped_column(
        ForeignKey("course_lessons.id", ondelete="CASCADE"), index=True
    )
    point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0)


class DailyTaskCompletion(Base):
    """每日任务完成记账；复合主键让重复完成同一条任务天然幂等。"""

    __tablename__ = "daily_task_completions"
    __table_args__ = (
        Index("ix_daily_task_completions_user_day", "user_id", "day"),
        CheckConstraint("minutes > 0"),
    )
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    minutes: Mapped[int] = mapped_column(Integer)
    task_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class TeachingSession(Identity, Owned, Created, Base):
    """Beta 1.20: immutable, versioned question bank and durable controller state."""

    __tablename__ = "teaching_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'paused', 'interrupted', 'done')"),
        CheckConstraint("phase IN ('diagnose', 'teach', 'checkpoint', 'practice', 'error_remedy', 'variant', 'summarize', 'retest')"),
        CheckConstraint("hint_level BETWEEN 0 AND 3"),
    )
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[str] = mapped_column(ForeignKey("lecture_blocks.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(20), default="diagnose")
    status: Mapped[str] = mapped_column(String(20), default="running")
    goal: Mapped[str] = mapped_column(Text)
    hint_level: Mapped[int] = mapped_column(Integer, default=0)
    reveal_used: Mapped[bool] = mapped_column(Boolean, default=False)
    rubric: Mapped[dict] = mapped_column(JSON)
    # A revision guards different simultaneous submissions, including reveal/finish.
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class SessionTurn(Identity, Created, Base):
    __tablename__ = "session_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "idx", name="uq_session_turns_idx"),
        CheckConstraint("role IN ('teacher', 'student', 'system')"),
        CheckConstraint("kind IN ('diagnose', 'teach', 'checkpoint', 'practice', 'remedy', 'variant', 'summary', 'reveal')"),
    )
    session_id: Mapped[str] = mapped_column(ForeignKey("teaching_sessions.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)



class CourseDiscussion(Identity, Owned, Created, Base):
    """One completed, course-scoped tutor exchange. Never a mastery record."""

    __tablename__ = "course_discussions"
    __table_args__ = (Index("ix_course_discussion_history", "user_id", "course_id", "created_at"),)
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    lesson_id: Mapped[str] = mapped_column(ForeignKey("course_lessons.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[str | None] = mapped_column(ForeignKey("lecture_blocks.id", ondelete="SET NULL"))
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
