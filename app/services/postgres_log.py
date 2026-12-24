"""The request log on Postgres: the real LogStore (ADR-018, slice B).

reserve() is ONE short transaction:
  1. SET LOCAL lock_timeout and statement_timeout (5 s), so a stuck lock gives
     a quick 503 instead of a request that hangs.
  2. pg_advisory_xact_lock(RESERVE_LOCK_KEY), in its own statement. Every
     reserve() in every server instance waits here, one at a time.
  3. clock_timestamp(): the time AFTER the lock was granted. now() would be
     the time the transaction began, which can be seconds earlier if we waited.
  4. Today's cost and the calls in the last 60 s, as later statements. In
     READ COMMITTED each statement sees everything committed before it
     started, including the rows of everyone who held the lock before us.
  5. limit_reached() (the same rule as InMemoryLogStore) -> refuse, or insert
     a "started" row with created_at = that time, and commit. Committing
     releases the lock.
finish() is a second short transaction that updates only its own row.
No transaction is open while the AI is called.

Any database problem (no DATABASE_URL, cannot connect, lock timeout) becomes
LogStoreUnavailable with a fixed message: never the connection string, which
holds a password. The chain turns it into 503 database_unavailable.

This module imports SQLAlchemy, so only code that really uses the database
imports it; app.main does not (tests/unit/test_cold_start.py).
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Engine, func, insert, select, text, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.database import get_engine
from app.models.db import RequestLog
from app.services.providers.base import Outcome
from app.services.usage_log import (
    WINDOW,
    LogStoreUnavailable,
    limit_reached,
    start_of_day_karachi,
)

# The number every reserve() queues on. Any fixed 64-bit number works, as long
# as all instances use the same one and nothing else uses it. These are the
# ASCII codes of "kebill01", so it is easy to recognise in pg_locks.
RESERVE_LOCK_KEY = 0x6B6562696C6C3031
DEFAULT_TIMEOUT_S = 5.0


def read_usage(conn: Connection, now: datetime) -> tuple[float, int, datetime | None]:
    """Today's cost, and the calls started in the 60 s before `now`.

    Same windows as InMemoryLogStore: cost since 00:00 Asia/Karachi (a null
    cost adds nothing: SUM skips nulls), calls with created_at > now - 60 s.

    Example (now = 24 Dec 12:00 UTC, rows at 11:59:30 cost 0.01 and 11:59:50
    cost null): -> (0.01, 2, 11:59:30)
    """
    spent = conn.execute(
        select(func.coalesce(func.sum(RequestLog.cost_usd), 0)).where(
            RequestLog.created_at >= start_of_day_karachi(now)
        )
    ).scalar_one()
    calls, oldest = conn.execute(
        select(func.count(), func.min(RequestLog.created_at)).where(
            RequestLog.created_at > now - WINDOW
        )
    ).one()
    return float(spent), calls, oldest


class PostgresLogStore:
    """LogStore backed by the request_log table.

    engine: leave out to use the app's engine (DATABASE_URL); tests pass one
    built from TEST_DATABASE_URL.
    """

    def __init__(
        self,
        cap_usd: float,
        max_calls: int,
        *,
        engine: Engine | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ):
        self.cap_usd = cap_usd
        self.max_calls = max_calls
        self.timeout_s = timeout_s
        self._engine = engine

    @classmethod
    def from_settings(cls, settings: Settings) -> "PostgresLogStore":
        return cls(settings.DAILY_COST_CAP_USD, settings.MAX_CALLS_PER_MINUTE)

    def engine(self) -> Engine:
        if self._engine is not None:
            return self._engine
        try:
            return get_engine()
        except Exception as exc:
            # No DATABASE_URL, a URL SQLAlchemy cannot parse (its message would
            # repeat the URL), or a driver that cannot load. Class name only.
            raise LogStoreUnavailable(f"no engine: {type(exc).__name__}") from None

    def _set_timeouts(self, conn: Connection) -> None:
        # SET LOCAL lasts until the end of this transaction only, so it is safe
        # behind Neon's pooler (PgBouncer), which shares server connections.
        # Plain numbers are milliseconds. int() keeps the SQL a fixed shape.
        ms = int(self.timeout_s * 1000)
        conn.execute(text(f"SET LOCAL lock_timeout = {ms}"))
        conn.execute(text(f"SET LOCAL statement_timeout = {ms}"))

    def reserve(self, provider: str, model: str) -> int:
        """Check the limits and write a "started" row, under one lock.

        Example: cap 0.50, max 10, 3 calls in the last minute, 0.12 spent today
          -> inserts row 57 (outcome "started") and returns 57.
        Raises LimitReached (nothing written) or LogStoreUnavailable.
        """
        engine = self.engine()
        try:
            with engine.connect() as conn:
                # Said explicitly (it is also Postgres's default): each
                # statement sees rows committed before it began.
                conn.execution_options(isolation_level="READ COMMITTED")
                with conn.begin():
                    self._set_timeouts(conn)
                    conn.execute(select(func.pg_advisory_xact_lock(RESERVE_LOCK_KEY)))
                    now = conn.execute(
                        select(func.clock_timestamp(type_=DateTime(timezone=True)))
                    ).scalar_one()
                    spent, calls, oldest = read_usage(conn, now)
                    refused = limit_reached(
                        spent_today_usd=spent,
                        calls_last_minute=calls,
                        oldest_call_at=oldest,
                        now=now,
                        cap_usd=self.cap_usd,
                        max_calls=self.max_calls,
                    )
                    if refused is not None:
                        raise refused  # rolls back; the lock is released
                    return conn.execute(
                        insert(RequestLog)
                        .values(created_at=now, provider=provider, model=model,
                                outcome="started")
                        .returning(RequestLog.id)
                    ).scalar_one()
        except (SQLAlchemyError, OSError) as exc:
            raise LogStoreUnavailable(f"reserve failed: {type(exc).__name__}") from None

    def finish(
        self,
        row_id: int,
        *,
        outcome: Outcome,
        latency_ms: int | None,
        input_tokens: int | None,
        output_tokens: int | None,
        cost_usd: float | None,
    ) -> None:
        """Fill in the reserved row. Touches no other row.

        Example: finish(57, outcome="ok", latency_ms=4210, input_tokens=2000,
          output_tokens=1000, cost_usd=0.00525) -> row 57 updated.
        Raises KeyError if the row does not exist, LogStoreUnavailable on a
        database problem.
        """
        engine = self.engine()
        try:
            with engine.begin() as conn:
                self._set_timeouts(conn)
                updated = conn.execute(
                    update(RequestLog)
                    .where(RequestLog.id == row_id)
                    .values(
                        outcome=outcome,
                        latency_ms=latency_ms,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        # str() first: Decimal(0.1) would keep float noise.
                        cost_usd=None if cost_usd is None else Decimal(str(cost_usd)),
                    )
                ).rowcount
        except (SQLAlchemyError, OSError) as exc:
            raise LogStoreUnavailable(f"finish failed: {type(exc).__name__}") from None
        if updated != 1:
            raise KeyError(row_id)
