from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
    Session,
)

from assistant.config import settings


class Base(DeclarativeBase):
    pass


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    telegram_username: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    language: Mapped[str] = mapped_column(String, default="en")
    timezone: Mapped[str] = mapped_column(String, default="UTC")
    # pending -> awaiting_consent -> awaiting_name -> awaiting_timezone -> awaiting_approval -> approved | blocked
    status: Mapped[str] = mapped_column(String, default="pending")
    onboarding_step: Mapped[str] = mapped_column(String, default="language")
    consent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Daily motivational + work brief. Sent once per calendar day in the user's
    # local tz when local hour matches briefing_hour. last_briefing_at prevents
    # duplicates across scheduler ticks.
    briefing_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    briefing_hour: Mapped[int] = mapped_column(Integer, default=8)
    last_briefing_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Birth info — used to derive astrological sign and feed the daily brief
    # with a personalized hint. All fields optional; the onboarding flow allows
    # the user to skip any of them.
    birth_date: Mapped[Optional[datetime]] = mapped_column(Date, nullable=True)
    birth_time: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # "HH:MM" 24h
    birth_city: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    birth_latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    birth_longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # aries | taurus | gemini | cancer | leo | virgo | libra | scorpio | sagittarius | capricorn | aquarius | pisces
    sun_sign: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    astrology_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    messages: Mapped[list["Message"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    reminders: Mapped[list["Reminder"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    contacts: Mapped[list["Contact"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String, nullable=False)  # user | assistant | tool | system
    content: Mapped[str] = mapped_column(Text, default="")
    tool_calls_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    user: Mapped[User] = relationship(back_populates="messages")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    priority: Mapped[str] = mapped_column(String, default="normal")  # low | normal | high
    status: Mapped[str] = mapped_column(String, default="open")  # open | done | cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="tasks")


class Reminder(Base):
    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    recurrence: Mapped[Optional[str]] = mapped_column(String, nullable=True)  # daily | weekly | monthly | None
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fired_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="reminders")


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    language: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="contacts")


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    retell_call_id: Mapped[Optional[str]] = mapped_column(String, unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | dialing | in_progress | ended | failed
    goal: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cost_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ScheduledCall(Base):
    __tablename__ = "scheduled_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | placed | cancelled
    call_id: Mapped[Optional[int]] = mapped_column(ForeignKey("calls.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action_type: Mapped[str] = mapped_column(String, nullable=False)  # call | email | event
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | approved | denied | expired
    telegram_message_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class FeatureTicket(Base):
    __tablename__ = "feature_tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    user_quote: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    suggested_capability: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="new")  # new | triaged | in_progress | done | rejected
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class UsageLimit(Base):
    __tablename__ = "usage_limits"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_call_minutes: Mapped[int] = mapped_column(Integer, default=30)
    daily_calls: Mapped[int] = mapped_column(Integer, default=10)
    calls_today: Mapped[int] = mapped_column(Integer, default=0)
    minutes_today: Mapped[int] = mapped_column(Integer, default=0)
    last_reset_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class UserMemory(Base):
    """Long-term facts/preferences about a user — injected into the agent's system prompt
    each turn and editable by both the agent (via tools) and the admin (via dashboard).
    """

    __tablename__ = "user_memories"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # personal_facts | preferences | relationships | locations | projects | general
    category: Mapped[str] = mapped_column(String, default="general")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[int] = mapped_column(Integer, default=1)  # 1 (low) .. 5 (critical)
    source: Mapped[str] = mapped_column(String, default="agent")  # agent | admin | import | consolidated
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # How many distinct turns/observations reinforce this memory. Starts at 1.
    evidence_count: Mapped[int] = mapped_column(Integer, default=1)
    # Last time the agent surfaced or re-confirmed this memory. Used for relevance ranking.
    last_referenced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # JSON array of message ids that grounded this memory. Optional, for audit.
    source_message_ids: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class MemoryReview(Base):
    """Audit log for the nightly memory-consolidation job, one row per run per user.

    `auto_applied_json` records changes the job applied automatically (merges,
    evidence bumps, fresh memories). `pending_json` records destructive or
    high-impact suggestions awaiting admin approval on the dashboard.
    """

    __tablename__ = "memory_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ran_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    messages_scanned: Mapped[int] = mapped_column(Integer, default=0)
    memories_before: Mapped[int] = mapped_column(Integer, default=0)
    memories_after: Mapped[int] = mapped_column(Integer, default=0)
    # status: ok | skipped | error
    status: Mapped[str] = mapped_column(String, default="ok")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    auto_applied_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pending_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RequestLog(Base):
    """One row per phase of a single inbound request (Telegram update, scheduler
    trigger, internal event). Rows with the same `trace_id` form the timeline
    of one logical request. Used by the admin dashboard for debugging, and by
    startup recovery to flip orphaned turns.

    Phase vocabulary (open-ended, stringly-typed for flexibility):
    - received / agent_start / agent_done / reply_sent — normal path
    - error / orphaned / timeout — terminal failure states
    - heartbeat — periodic liveness markers (no trace_id, no user_id)
    """

    __tablename__ = "request_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    trace_id: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    telegram_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    update_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    handler: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # received | agent_start | agent_done | reply_sent | error | orphaned | timeout | heartbeat
    phase: Mapped[str] = mapped_column(String, nullable=False, index=True)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, index=True
    )


class MemoryReviewItem(Base):
    """One pending destructive/high-impact suggestion from a review, awaiting admin action."""

    __tablename__ = "memory_review_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("memory_reviews.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # action: retire | rewrite | demote | promote
    action: Mapped[str] = mapped_column(String, nullable=False)
    target_memory_id: Mapped[Optional[int]] = mapped_column(ForeignKey("user_memories.id"), nullable=True)
    # JSON-encoded proposal (new content, new importance, reasoning, etc.)
    proposal_json: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # status: pending | applied | rejected
    status: Mapped[str] = mapped_column(String, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resolved_by_admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("admins.id"), nullable=True)


# --- Engine / session ---

engine = create_engine(settings.database_url, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def get_session() -> Session:
    return SessionLocal()


def init_db() -> None:
    Base.metadata.create_all(engine)
    _apply_lightweight_migrations()


def _apply_lightweight_migrations() -> None:
    """Add columns introduced after the initial schema without requiring alembic.

    SQLite's ALTER TABLE ADD COLUMN is non-destructive and fast. We read
    existing columns via PRAGMA and only add what's missing. Each new column
    MUST either be nullable or carry a default, so existing rows backfill.
    """
    from sqlalchemy import text

    migrations: list[tuple[str, str, str]] = [
        # (table, column, "ALTER TABLE ... ADD COLUMN ...")
        ("user_memories", "evidence_count",
         "ALTER TABLE user_memories ADD COLUMN evidence_count INTEGER DEFAULT 1"),
        ("user_memories", "last_referenced_at",
         "ALTER TABLE user_memories ADD COLUMN last_referenced_at DATETIME"),
        ("user_memories", "source_message_ids",
         "ALTER TABLE user_memories ADD COLUMN source_message_ids TEXT"),
        ("users", "briefing_enabled",
         "ALTER TABLE users ADD COLUMN briefing_enabled BOOLEAN DEFAULT 1"),
        ("users", "briefing_hour",
         "ALTER TABLE users ADD COLUMN briefing_hour INTEGER DEFAULT 8"),
        ("users", "last_briefing_at",
         "ALTER TABLE users ADD COLUMN last_briefing_at DATETIME"),
        ("users", "birth_date",
         "ALTER TABLE users ADD COLUMN birth_date DATE"),
        ("users", "birth_time",
         "ALTER TABLE users ADD COLUMN birth_time VARCHAR"),
        ("users", "birth_city",
         "ALTER TABLE users ADD COLUMN birth_city VARCHAR"),
        ("users", "birth_latitude",
         "ALTER TABLE users ADD COLUMN birth_latitude FLOAT"),
        ("users", "birth_longitude",
         "ALTER TABLE users ADD COLUMN birth_longitude FLOAT"),
        ("users", "sun_sign",
         "ALTER TABLE users ADD COLUMN sun_sign VARCHAR"),
        ("users", "astrology_enabled",
         "ALTER TABLE users ADD COLUMN astrology_enabled BOOLEAN DEFAULT 1"),
    ]
    with engine.begin() as conn:
        for table, column, ddl in migrations:
            cols = [row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
            if column not in cols:
                conn.exec_driver_sql(ddl)
