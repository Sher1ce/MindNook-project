import threading
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.schema import CreateIndex

from .config import get_settings

_clock_lock = threading.Lock()
_last_timestamp = datetime.min


def now() -> datetime:
    # 数据库统一存储 UTC 无时区时间，序列化时附加 UTC 标记。
    # Windows 上 datetime.now() 只有约 15.6ms 精度，同一批写入可能落在同一时刻，
    # 导致“最近一次作答/事件”按 id 随机排序；这里保证进程内严格递增。
    global _last_timestamp
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    with _clock_lock:
        if stamp <= _last_timestamp:
            stamp = _last_timestamp + timedelta(microseconds=1)
        _last_timestamp = stamp
    return stamp


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)


class Owned:
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: get_settings().default_user_id, index=True
    )


class Created:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class User(Identity, Owned, Created, Base):
    __tablename__ = "users"


class LearnerProfile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    goal: Mapped[str] = mapped_column(String(20), default="期末")
    level: Mapped[str] = mapped_column(String(100), default="未设置")
    preference: Mapped[str] = mapped_column(String(20), default="先思路")
    daily_minutes: Mapped[int] = mapped_column(Integer, default=30)


class Subject(Identity, Owned, Created, Base):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(20), default="#6366f1")
    icon: Mapped[str] = mapped_column(String(8), default="📘")
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))

class Chapter(Identity, Owned, Created, Base):
    __tablename__ = "chapters"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    order_index: Mapped[int] = mapped_column(Integer, default=0)


class Document(Identity, Owned, Created, Base):
    __tablename__ = "documents"
    chapter_id: Mapped[str | None] = mapped_column(ForeignKey("chapters.id", ondelete="SET NULL"), index=True)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20))
    source_url: Mapped[str | None] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="processing")
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_status: Mapped[str] = mapped_column(String(20), default="none")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class PaperAnalysis(Identity, Owned, Created, Base):
    __tablename__ = "paper_analyses"
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    quiz_id: Mapped[str | None] = mapped_column(ForeignKey("quizzes.id", ondelete="SET NULL"))


class PaperComparison(Identity, Owned, Created, Base):
    __tablename__ = "paper_comparisons"
    title: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    source_analysis_ids: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    note_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"))


class Chunk(Identity, Owned, Created, Base):
    __tablename__ = "chunks"
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(Text)
    locator: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    section_id: Mapped[str | None] = mapped_column(String(40), index=True)
    source: Mapped[str | None] = mapped_column(String(30))


class ArchiveJob(Identity, Owned, Created, Base):
    __tablename__ = "archive_jobs"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(100), default="排队中")
    max_batches: Mapped[int] = mapped_column(Integer, default=40)
    incremental: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mode: Mapped[str | None] = mapped_column(String(20))
    base_job_id: Mapped[str | None] = mapped_column(String(36))
    archive_version_id: Mapped[str | None] = mapped_column(String(36))
    changed: Mapped[int | None] = mapped_column(Integer)
    unchanged: Mapped[int | None] = mapped_column(Integer)
    removed: Mapped[int | None] = mapped_column(Integer)
    fallback_reason: Mapped[str | None] = mapped_column(String(30))
    input_snapshot: Mapped[dict | None] = mapped_column(JSON)
    doc_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    result: Mapped[dict | None] = mapped_column(JSON)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    # 同时到达的请求也只能创建一个活动任务。
    __table_args__ = (Index(
        "uq_archive_jobs_active_subject", "user_id", "subject_id", unique=True,
        sqlite_where=status.in_(("queued", "running")),
        postgresql_where=status.in_(("queued", "running")),
    ),)


class ChatSession(Identity, Owned, Created, Base):
    __tablename__ = "chat_sessions"
    title: Mapped[str] = mapped_column(Text, default="新对话")
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ChatMessage(Identity, Owned, Created, Base):
    __tablename__ = "chat_messages"
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    web_citations: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    web_search_used: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    web_search_local_coverage: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    web_search_query: Mapped[str | None] = mapped_column(Text)
    web_search_skipped_reason: Mapped[str | None] = mapped_column(String(30).evaluates_none(), default="off", server_default="off")


class WebUsage(Identity, Owned, Base):
    """每日联网额度；同一天同一用户只有一行。"""

    __tablename__ = "web_usage"
    __table_args__ = (UniqueConstraint("user_id", "date"),)
    date: Mapped[str] = mapped_column(String(10))
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Quiz(Identity, Owned, Created, Base):
    __tablename__ = "quizzes"
    title: Mapped[str] = mapped_column(Text)
    document_ids: Mapped[list] = mapped_column(JSON, default=list)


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


class GoodQuestion(Identity, Owned, Created, Base):
    __tablename__ = "good_questions"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id"),
        CheckConstraint("category IN ('classic', 'comprehensive', 'trap')"),
        CheckConstraint("status IN ('suggested', 'accepted', 'rejected')"),
        CheckConstraint("score >= 0 AND score <= 1"),
    )
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), index=True)
    verified_knowledge_point_ids: Mapped[list[str] | None] = mapped_column(JSON)
    category: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    version: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="suggested")


class QuestionVariant(Identity, Owned, Created, Base):
    __tablename__ = "question_variants"
    original_question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), unique=True)
    quiz_id: Mapped[str] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), unique=True)
    submitted: Mapped[bool] = mapped_column(Boolean, default=False)


class QuizAttempt(Identity, Owned, Base):
    __tablename__ = "quiz_attempts"
    quiz_id: Mapped[str] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[float] = mapped_column(Float)
    answers: Mapped[dict | None] = mapped_column(JSON)
    results: Mapped[list | None] = mapped_column(JSON)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AnswerCorrection(Identity, Owned, Created, Base):
    __tablename__ = "answer_corrections"
    __table_args__ = (UniqueConstraint("user_id", "question_hash"),)
    question_hash: Mapped[str] = mapped_column(String(64))
    question_text: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), default="user")


class ReviewItem(Identity, Owned, Created, Base):
    __tablename__ = "review_items"
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), unique=True
    )
    document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    wrong_count: Mapped[int] = mapped_column(Integer, default=1)
    consecutive_correct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_review_date: Mapped[date | None] = mapped_column(Date)
    reviews_today: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    interval_days: Mapped[float] = mapped_column(Float, default=1)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    due_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="learning")


class UserSettings(Base):
    __tablename__ = "user_settings"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    review_daily_quota: Mapped[int] = mapped_column(Integer, default=10, server_default="10")


class ReviewHistory(Identity, Owned, Created, Base):
    __tablename__ = "review_history"
    review_item_id: Mapped[str] = mapped_column(
        ForeignKey("review_items.id", ondelete="CASCADE"), index=True)
    answer: Mapped[str] = mapped_column(Text)
    correct: Mapped[bool] = mapped_column(Boolean)
    quality: Mapped[int | None] = mapped_column(Integer)
    interval_days: Mapped[float] = mapped_column(Float)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))


class Card(Identity, Owned, Created, Base):
    __tablename__ = "cards"
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    source_quote: Mapped[str | None] = mapped_column(Text)


class KnowledgePoint(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_points"
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    importance: Mapped[int] = mapped_column(Integer, default=3)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)  # Deprecated legacy cache; never a decision input.
    understanding_status: Mapped[str] = mapped_column(
        String(20), default="没接触过", server_default="没接触过")
    legacy_understanding_status: Mapped[str | None] = mapped_column(String(20))
    calibrated: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    explained_at: Mapped[datetime | None] = mapped_column(DateTime)
    status_reason: Mapped[str | None] = mapped_column(Text)
    status_request_key: Mapped[str | None] = mapped_column(String(64))
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    review_correct: Mapped[int] = mapped_column(Integer, default=0)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Analogy(Identity, Owned, Created, Base):
    __tablename__ = "analogies"
    __table_args__ = (
        CheckConstraint("length(trim(concept)) BETWEEN 1 AND 40"),
        CheckConstraint("length(trim(analogy)) BETWEEN 1 AND 200"),
        CheckConstraint("source IN ('manual', 'extracted', 'golden')"),
        Index("uq_analogies_user_subject_content", "user_id", "subject_id", "concept", "analogy", unique=True),
        Index("ix_analogies_user_subject_created", "user_id", "subject_id", "created_at"),
        Index("ix_analogies_user_point_created", "user_id", "knowledge_point_id", "created_at"),
    )
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"))
    concept: Mapped[str] = mapped_column(String(40))
    analogy: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20), default="manual")


# create_all also repairs missing indexes on an existing table, without touching db.py.
for _analogy_index in Analogy.__table__.indexes:
    event.listen(Base.metadata, "after_create", CreateIndex(_analogy_index, if_not_exists=True))


class KnowledgeEvidence(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_evidence"
    __table_args__ = (
        CheckConstraint("source IN ('quiz', 'photo', 'lesson', 'self', 'review', 'variant', 'explain', 'correction')"),
        Index("ix_knowledge_evidence_point_user_time", "knowledge_point_id", "user_id", "created_at"),
        UniqueConstraint("user_id", "knowledge_point_id", "dedupe_key", name="uq_knowledge_evidence_origin"),
    )
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"))
    # Evidence survives deletion of its original quiz/question.
    question_id: Mapped[str | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"))
    correct: Mapped[bool | None] = mapped_column(Boolean)
    independent: Mapped[bool | None] = mapped_column(Boolean)
    used_hint: Mapped[bool] = mapped_column(Boolean, default=False)
    used_answer: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class TodayKnowledgeCompletion(Base):
    __tablename__ = "today_knowledge_completions"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True,
    )


class KnowledgePointDocument(Identity, Base):
    __tablename__ = "kp_documents"
    __table_args__ = (UniqueConstraint("knowledge_point_id", "document_id"),)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class KnowledgePointQuestion(Identity, Base):
    __tablename__ = "kp_questions"
    __table_args__ = (UniqueConstraint("knowledge_point_id", "question_id"),)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True
    )
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True
    )


class UserWord(Identity, Owned, Created, Base):
    __tablename__ = "user_words"
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (UniqueConstraint("user_id", "word"),)
    word: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(20), default="new")
    interval_days: Mapped[float] = mapped_column(Float, default=0)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    due_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    phonetic_uk: Mapped[str] = mapped_column(String(200), default="")
    phonetic_us: Mapped[str] = mapped_column(String(200), default="")
    examples: Mapped[list] = mapped_column(JSON, default=list)


class WordExampleCache(Base):
    """按用户、单词缓存的 LLM 例句；不因生成自动加入生词本。"""

    __tablename__ = "word_example_cache"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    word: Mapped[str] = mapped_column(String(100), primary_key=True)
    examples: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WordReview(Identity, Owned, Created, Base):
    __tablename__ = "word_reviews"
    word: Mapped[str] = mapped_column(String(100), index=True)
    result: Mapped[str] = mapped_column(String(20))
    interval_days: Mapped[float] = mapped_column(Float, default=0)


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

class IdempotentRequest(Identity, Owned, Created, Base):
    __tablename__ = "idempotent_requests"
    __table_args__ = (UniqueConstraint("user_id", "scope", "key"),)
    scope: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(200))
    payload_hash: Mapped[str] = mapped_column(String(64))
    token: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), default="running")
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime)
    response: Mapped[dict | None] = mapped_column(JSON)


class Course(Identity, Owned, Created, Base):
    """S2 课程：来源资料 + 学习目标 → 可编辑的课时大纲。"""

    __tablename__ = "courses"
    __table_args__ = (Index("uq_courses_user_request", "user_id", "request_id", unique=True),)
    request_id: Mapped[str | None] = mapped_column(String(200))
    stable_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": stable_version}
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    source_document_ids: Mapped[list] = mapped_column(JSON, default=list)
    goal: Mapped[str | None] = mapped_column(Text)
    total_lessons: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class CourseLesson(Identity, Owned, Created, Base):
    """课时；删除课程时由数据库外键级联删除，quiz 与知识点保留。"""

    __tablename__ = "course_lessons"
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


class DailyQuote(Identity, Created, Base):
    """今日名言语料；只收录可核实的公有领域来源，按 text 去重。"""

    __tablename__ = "daily_quotes"
    __table_args__ = (UniqueConstraint("text", name="uq_daily_quotes_text"),)
    text: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(20), index=True)
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


class QuoteFavorite(Base):
    """用户收藏；user_id + quote_id 复合主键，删除名言时级联清理。"""

    __tablename__ = "quote_favorites"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    quote_id: Mapped[str] = mapped_column(
        ForeignKey("daily_quotes.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class QuotePreference(Base):
    """今日名言偏好；未保存时读取默认值，不产生写入。"""

    __tablename__ = "quote_preferences"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    quote_categories: Mapped[str] = mapped_column(String(20), default="all", server_default="all")
    quote_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


# T40：助教默认教法；style 列按 JSON 存储，缺省键读取时补齐。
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
        String(100), default=lambda: get_settings().default_user_id, index=True
    )
    persona: Mapped[str] = mapped_column(Text, default="")
    style: Mapped[dict] = mapped_column(JSON, default=lambda: dict(ASSISTANT_STYLE_DEFAULT))
    contract: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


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
    content_md: Mapped[str] = mapped_column(Text, default="")
    # 主讲教练生成的讲解正文；与原始讲义 content_md 分开存放，重复请求直接复用。
    teaching_md: Mapped[str] = mapped_column(Text, default="", server_default="")
    questions: Mapped[list] = mapped_column(JSON, default=list)
    source_doc_ids: Mapped[list] = mapped_column(JSON, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), default="ready")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class LearningEvent(Base):
    """记录员写入的学习事实；idempotency_key 唯一（可空）防止重复计分。"""

    __tablename__ = "learning_events"
    __table_args__ = (
        Index("ix_learning_events_user_subject_created", "user_id", "subject_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: get_settings().default_user_id, index=True
    )
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    knowledge_point_id: Mapped[str | None] = mapped_column(String(36))
    block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL"), index=True
    )
    question_id: Mapped[str | None] = mapped_column(String(36))
    correct: Mapped[bool | None] = mapped_column(Boolean)
    score: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class BlockAttempt(Base):
    """讲义块作答原始记录；未批改时 correct 记 False，事件里 correct 留空。"""

    __tablename__ = "block_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    block_id: Mapped[str] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: get_settings().default_user_id, index=True
    )
    question_id: Mapped[str | None] = mapped_column(String(36))
    answer: Mapped[str] = mapped_column(Text, default="")
    correct: Mapped[bool] = mapped_column(Boolean, default=False)
    used_hint: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class KnowledgeNote(Base):
    """归纳师的一次归纳批次；user+subject+batch_key 唯一，重复请求直接复用。"""

    __tablename__ = "knowledge_notes"
    __table_args__ = (
        UniqueConstraint("user_id", "subject_id", "batch_key", name="uq_knowledge_notes_batch"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: get_settings().default_user_id, index=True
    )
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    batch_key: Mapped[str] = mapped_column(String(200), index=True)
    note_md: Mapped[str] = mapped_column(Text, default="")
    draft_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class KnowledgeDraft(Base):
    """待确认的知识点草稿；确认后记录派生出的知识点，拒绝后不可再确认。"""

    __tablename__ = "knowledge_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'confirmed', 'rejected')"),
        Index("ix_knowledge_drafts_user_subject_status", "user_id", "subject_id", "status"),
        Index("ix_knowledge_drafts_batch_key", "batch_key"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: get_settings().default_user_id, index=True
    )
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    essence: Mapped[str] = mapped_column(Text, default="")
    pitfall: Mapped[str] = mapped_column(Text, default="")
    source_block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    batch_key: Mapped[str] = mapped_column(String(200))
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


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


class MistakeState(Identity, Owned, Created, Base):
    """错题三态：待验证 / 已订正 / 已复做对。

    独立于 review_items.status（复习调度状态）与 questions，避免把调度状态
    误当作答证据；原始作答快照与转态审计分开保存，历史不被覆盖。
    """

    __tablename__ = "mistake_states"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_mistake_states_user_item"),
        CheckConstraint("status IN ('pending', 'corrected', 'redo_passed')"),
        CheckConstraint("cycle >= 1"),
        Index("ix_mistake_states_user_status_redo", "user_id", "status", "redo_at"),
        Index("ix_mistake_states_user_question", "user_id", "question_id"),
    )
    # `question:{question_id}` 或 `block:{block_id}:{question_key}`；不按题干模糊合并。
    item_key: Mapped[str] = mapped_column(String(200))
    question_id: Mapped[str | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"))
    block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL"))
    question_key: Mapped[str | None] = mapped_column(String(200))
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    point_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    cause: Mapped[str | None] = mapped_column(Text)
    fix: Mapped[str | None] = mapped_column(Text)
    cycle: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # 手写乐观锁：冲突时由服务端回 409，不依赖 SQLAlchemy 的隐式版本异常。
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    origin_ref: Mapped[dict | None] = mapped_column(JSON)
    last_wrong_ref: Mapped[dict | None] = mapped_column(JSON)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime)
    redo_at: Mapped[datetime | None] = mapped_column(DateTime)
    redone_at: Mapped[datetime | None] = mapped_column(DateTime)
    redo_evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_evidence.id", ondelete="SET NULL"))
    calibration_reason: Mapped[str | None] = mapped_column(Text)
    origin_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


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
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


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
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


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
