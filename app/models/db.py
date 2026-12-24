"""Database table classes (SQLAlchemy).

Kept apart from app/models/api.py: those describe JSON replies, these describe
tables. Each class here must match a migration in migrations/versions; a
Postgres test checks that Alembic finds no difference (compare_metadata).

Importing this module loads SQLAlchemy, so app.main never imports it.
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Parent of every table class. Alembic reads Base.metadata to know the tables."""


class RequestLog(Base):
    """One row per AI try (ADR-018): what was called, how it went, what it cost.

    Written as "started" by reserve() before the call and filled in by
    finish() afterwards. Used to enforce the daily cap and the per-minute limit.
    No bill data, file name, IP address or personal field: by design, there is
    no column where they could go.
    """

    __tablename__ = "request_log"
    # The two limit queries filter on created_at ("since midnight", "last 60 s").
    __table_args__ = (Index("ix_request_log_created_at", "created_at"),)

    # GENERATED ALWAYS: only the database hands out ids, the app cannot pick one.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # TIMESTAMPTZ: an exact moment, so "midnight in Karachi" is unambiguous.
    # reserve() sets it to clock_timestamp(); the default is for manual inserts.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)  # "gemini"
    model: Mapped[str] = mapped_column(String(64), nullable=False)  # "gemini-3.8-flash"
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # "started", "ok", ...
    # Null = not known (still running, or the call timed out): never a guess.
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # NUMERIC, not float: exact decimal dollars, so sums don't drift.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
