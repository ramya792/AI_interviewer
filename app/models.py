import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (UniqueConstraint("email", name="uq_user_accounts_email"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccountSession(Base):
    __tablename__ = "account_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_secret_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    candidate_name: Mapped[str] = mapped_column(String(80), nullable=False)
    target_role: Mapped[str | None] = mapped_column(String(100))
    mode: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(30), default="CREATED")
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    question_limit: Mapped[int] = mapped_column(Integer, default=8)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped["ResumeProfile | None"] = relationship(back_populates="session", cascade="all, delete-orphan", uselist=False)
    turns: Mapped[list["InterviewTurn"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    result: Mapped["InterviewResult | None"] = relationship(back_populates="session", cascade="all, delete-orphan", uselist=False)
    video_agent: Mapped["VideoInterviewAgent | None"] = relationship(back_populates="session", cascade="all, delete-orphan", uselist=False)


class VideoInterviewAgent(Base):
    __tablename__ = "video_interview_agents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), unique=True)
    agent_id: Mapped[str] = mapped_column(String(100), unique=True)
    conversation_id: Mapped[str | None] = mapped_column(String(100))
    agent_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    cleanup_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped["InterviewSession"] = relationship(back_populates="video_agent")


class ResumeProfile(Base):
    __tablename__ = "resume_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), unique=True)
    filename: Mapped[str] = mapped_column(String(255))
    sanitized_summary_json: Mapped[str] = mapped_column(Text)
    extraction_status: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    session: Mapped["InterviewSession"] = relationship(back_populates="profile")


class InterviewTurn(Base):
    __tablename__ = "interview_turns"
    __table_args__ = (UniqueConstraint("session_id", "question_number", name="uq_session_question"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"))
    question_number: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(50))
    question_text: Mapped[str] = mapped_column(Text)
    answer_text: Mapped[str | None] = mapped_column(Text)
    answer_status: Mapped[str] = mapped_column(String(20), default="PENDING")
    answer_source: Mapped[str | None] = mapped_column(String(20))
    idempotency_key: Mapped[str | None] = mapped_column(String(255), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    session: Mapped["InterviewSession"] = relationship(back_populates="turns")
    evaluation: Mapped["QuestionEvaluation | None"] = relationship(back_populates="turn", cascade="all, delete-orphan", uselist=False)


class QuestionEvaluation(Base):
    __tablename__ = "question_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    turn_id: Mapped[str] = mapped_column(ForeignKey("interview_turns.id", ondelete="CASCADE"), unique=True)
    accuracy: Mapped[int] = mapped_column(Integer)
    relevance: Mapped[int] = mapped_column(Integer)
    reasoning: Mapped[int] = mapped_column(Integer)
    clarity: Mapped[int] = mapped_column(Integer)
    feedback_json: Mapped[str] = mapped_column(Text)
    rubric_version: Mapped[str] = mapped_column(String(20), default="1.0")
    model_id: Mapped[str] = mapped_column(String(100))
    turn: Mapped["InterviewTurn"] = relationship(back_populates="evaluation")


class InterviewResult(Base):
    __tablename__ = "interview_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(ForeignKey("interview_sessions.id", ondelete="CASCADE"), unique=True)
    total_score: Mapped[float | None] = mapped_column(Float)
    answered_count: Mapped[int] = mapped_column(Integer)
    presented_count: Mapped[int] = mapped_column(Integer)
    is_partial: Mapped[bool] = mapped_column(Boolean)
    strengths_json: Mapped[str] = mapped_column(Text)
    improvements_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    session: Mapped["InterviewSession"] = relationship(back_populates="result")
