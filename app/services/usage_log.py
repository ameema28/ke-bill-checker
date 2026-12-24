"""The request log and spending limits: reserve before calling (ADR-018).

Every AI try first calls reserve(provider, model). In one short step this
checks today's cost against the daily cap and the number of calls in the last
60 seconds, then writes a row with outcome "started". Only then is the AI
called. Afterwards finish(row_id, ...) fills in the real outcome, time taken,
tokens and cost.

Why reserve first: with "check, call, then insert", 50 requests arriving
together all see the same old numbers and all pass a limit of 10 (tested on
Postgres 16). Reserving inside one locked transaction makes them queue.

This file holds the contract (LogStore), the pure limit rules, and an
in-memory store for tools and tests. The Postgres store comes in slice B.
The log never holds bill data, file names or IP addresses.
"""
import itertools
import math
import threading
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from typing import Callable, Literal, Protocol

from app.services.costs import KARACHI
from app.services.providers.base import Outcome

LimitKind = Literal["daily_cap", "per_minute"]
WINDOW = timedelta(seconds=60)


class LimitReached(Exception):
    """The daily cap or the per-minute limit stops this call."""

    def __init__(self, kind: LimitKind, retry_after_s: int):
        super().__init__(f"{kind} reached; retry after {retry_after_s} s")
        self.kind = kind
        self.retry_after_s = retry_after_s


class LogStoreUnavailable(Exception):
    """The log cannot be used (not configured or not reachable).

    Without it the cap cannot be checked, so no AI call is made.
    """


class LogStore(Protocol):
    """What the extraction chain needs from the request log.

    Both methods are ordinary (blocking) functions; the chain runs them in a
    worker thread so the server keeps serving other requests meanwhile.
    """

    def reserve(self, provider: str, model: str) -> int:
        """Check the limits and write a "started" row; return its id.

        Raises LimitReached or LogStoreUnavailable. Never keeps a transaction
        open after it returns.
        """
        ...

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
        """Fill in what happened on the reserved row."""
        ...


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def start_of_day_karachi(now: datetime) -> datetime:
    """Midnight in Karachi that began today's cap, as a UTC time.

    Examples:
        2026-12-24 18:59 UTC (23:59 in Karachi) -> 2026-12-23 19:00 UTC
        2026-12-24 19:00 UTC (00:00 in Karachi) -> 2026-12-24 19:00 UTC
    """
    local = now.astimezone(KARACHI)
    midnight = datetime.combine(local.date(), time(0), tzinfo=KARACHI)
    return midnight.astimezone(timezone.utc)


def seconds_until_next_karachi_midnight(now: datetime) -> int:
    """Whole seconds until the cap resets (at least 1). Used for Retry-After."""
    next_midnight = start_of_day_karachi(now) + timedelta(days=1)
    return max(1, math.ceil((next_midnight - now).total_seconds()))


def limit_reached(
    *,
    spent_today_usd: float,
    calls_last_minute: int,
    oldest_call_at: datetime | None,
    now: datetime,
    cap_usd: float,
    max_calls: int,
) -> LimitReached | None:
    """Decide whether one more call is allowed. Pure: the numbers are passed in.

    - Cap: refused once today's cost has REACHED the cap.
    - Per minute: refused when max_calls calls already started in the last
      60 s, so there are never more than max_calls in any 60 s window.

    Examples (cap 0.50, max 10):
        spent 0.50, calls 0  -> LimitReached("daily_cap", seconds to midnight PKT)
        spent 0.10, calls 10 -> LimitReached("per_minute", seconds until the oldest is 60 s old)
        spent 0.10, calls 9  -> None (allowed)
    """
    if spent_today_usd >= cap_usd:
        return LimitReached("daily_cap", seconds_until_next_karachi_midnight(now))
    if calls_last_minute >= max_calls:
        if oldest_call_at is None:
            wait = 60
        else:
            wait = math.ceil((oldest_call_at + WINDOW - now).total_seconds())
        return LimitReached("per_minute", min(60, max(1, wait)))
    return None


@dataclass(frozen=True)
class LogRow:
    """One row of the request log. No bill data, file name or IP: by design."""

    id: int
    created_at: datetime
    provider: str
    model: str
    outcome: Outcome = "started"
    latency_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None


class InMemoryLogStore:
    """A LogStore that keeps rows in a list, with the same limit rules.

    Used by tools/try_extract.py (one person, one run, no database) and by
    tests. Leave cap_usd / max_calls as None to switch a limit off.
    A lock makes reserve() all-or-nothing, like the database version.
    """

    def __init__(
        self,
        cap_usd: float | None = None,
        max_calls: int | None = None,
        now: Callable[[], datetime] = utc_now,
    ):
        self.cap_usd = cap_usd
        self.max_calls = max_calls
        self.now = now
        self.rows: list[LogRow] = []
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def reserve(self, provider: str, model: str) -> int:
        with self._lock:
            now = self.now()
            today = start_of_day_karachi(now)
            recent = [row for row in self.rows if row.created_at > now - WINDOW]
            refused = limit_reached(
                spent_today_usd=sum(
                    row.cost_usd or 0 for row in self.rows if row.created_at >= today
                ),
                calls_last_minute=len(recent),
                oldest_call_at=min((row.created_at for row in recent), default=None),
                now=now,
                cap_usd=self.cap_usd if self.cap_usd is not None else math.inf,
                max_calls=self.max_calls if self.max_calls is not None else math.inf,
            )
            if refused is not None:
                raise refused
            row = LogRow(id=next(self._ids), created_at=now, provider=provider, model=model)
            self.rows.append(row)
            return row.id

    def finish(self, row_id: int, **values) -> None:
        with self._lock:
            for index, row in enumerate(self.rows):
                if row.id == row_id:
                    self.rows[index] = replace(row, **values)
                    return
            raise KeyError(row_id)
