"""复域：目标、稳定日计划、两阶段会话与每周随堂测；不改 user_words。"""
from datetime import date

from sqlalchemy import JSON, CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Created, Identity, Owned

__all__ = ["WordGoal", "WordTaskCompletion", "WordStageQuiz", "WordPlanDay", "WordLearningSession"]


class WordGoal(Identity, Owned, Created, Base):
    __tablename__ = "word_goals"
    __table_args__ = (CheckConstraint("target_per_week > 0"),)
    book: Mapped[str] = mapped_column(String(20))
    target_per_week: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")


class WordTaskCompletion(Identity, Owned, Created, Base):
    __tablename__ = "word_task_completions"
    __table_args__ = (UniqueConstraint("user_id", "goal_id", "date"),)
    goal_id: Mapped[str] = mapped_column(ForeignKey("word_goals.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    words_done: Mapped[int] = mapped_column(Integer, default=0)
    groups_done: Mapped[int] = mapped_column(Integer, default=0)


class WordPlanDay(Identity, Owned, Created, Base):
    __tablename__ = "word_plan_days"
    __table_args__ = (UniqueConstraint("user_id", "goal_id", "date"),)
    goal_id: Mapped[str] = mapped_column(ForeignKey("word_goals.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    words: Mapped[list] = mapped_column(JSON, default=list)


class WordLearningSession(Identity, Owned, Created, Base):
    __tablename__ = "word_learning_sessions"
    __table_args__ = (UniqueConstraint("user_id", "goal_id", "date", "group_index"),)
    goal_id: Mapped[str] = mapped_column(ForeignKey("word_goals.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    group_index: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20), default="group")
    stage: Mapped[str] = mapped_column(String(20), default="flashcard")
    words: Mapped[list] = mapped_column(JSON)
    self_checks: Mapped[dict] = mapped_column(JSON, default=dict)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class WordStageQuiz(Identity, Owned, Created, Base):
    __tablename__ = "word_stage_quizzes"
    __table_args__ = (UniqueConstraint("user_id", "goal_id", "week_start"),)
    goal_id: Mapped[str] = mapped_column(ForeignKey("word_goals.id", ondelete="CASCADE"))
    week_start: Mapped[date] = mapped_column(Date)
    quiz_id: Mapped[str] = mapped_column(ForeignKey("word_learning_sessions.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20), default="ready")
