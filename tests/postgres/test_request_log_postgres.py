"""request_log and PostgresLogStore on a real Postgres (ADR-018, slice B).

Run in CI against a postgres:18 service (Neon's major version); skip on a PC without one.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, insert, inspect, select, text

from app.models.db import Base, RequestLog
from app.services.postgres_log import RESERVE_LOCK_KEY, PostgresLogStore, read_usage
from app.services.usage_log import LimitReached, LogStoreUnavailable, start_of_day_karachi
from tests.postgres.pg_helpers import db_now, is_local_only, run_alembic

pytestmark = pytest.mark.postgres

NO_LIMITS = dict(cap_usd=1_000.0, max_calls=1_000)
# 24 Dec 2026 12:00 UTC = 17:00 in Karachi; that day began at 23 Dec 19:00 UTC.
NOON_UTC = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
KARACHI_MIDNIGHT = datetime(2026, 12, 23, 19, 0, tzinfo=timezone.utc)


def add_row(engine, created_at, cost=None, outcome="ok"):
    with engine.begin() as conn:
        conn.execute(insert(RequestLog).values(
            created_at=created_at, provider="gemini", model="gemini-3.8-flash",
            outcome=outcome, cost_usd=cost,
        ))


def all_rows(engine):
    with engine.connect() as conn:
        return conn.execute(select(RequestLog).order_by(RequestLog.id)).all()


def usage_at(engine, now):
    with engine.connect() as conn:
        return read_usage(conn, now)


# --- safety guard (needs no database) ---


@pytest.mark.parametrize("url, local", [
    ("postgresql://u:p@localhost:5432/t", True),
    ("postgresql://u:p@127.0.0.1/t", True),
    ("postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb", False),
    ("postgresql://u:p@localhost/t?host=ep-x.neon.tech", False),
    ("postgresql://u:p@localhost.evil.example/t", False),
    ("postgresql:///t", False),  # no host: libpq would use PGHOST
])
def test_only_local_databases_are_accepted(url, local):
    assert is_local_only(url) is local


# --- migration ---


def test_migration_down_removes_and_up_restores_request_log(migrated_engine, test_database_url):
    run_alembic(test_database_url, "downgrade", "0001")
    assert "request_log" not in inspect(migrated_engine).get_table_names()

    run_alembic(test_database_url, "upgrade", "head")
    inspector = inspect(migrated_engine)
    assert "request_log" in inspector.get_table_names()
    assert [index["name"] for index in inspector.get_indexes("request_log")] == [
        "ix_request_log_created_at"
    ]


def test_model_matches_migration(engine):
    # What "alembic revision --autogenerate" would see: no difference at all.
    with engine.connect() as conn:
        context = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        assert compare_metadata(context, Base.metadata) == []


def test_created_at_is_timezone_aware(engine):
    PostgresLogStore(**NO_LIMITS, engine=engine).reserve("gemini", "gemini-3.8-flash")

    with engine.connect() as conn:
        column_type = conn.execute(text(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'request_log' AND column_name = 'created_at'"
        )).scalar_one()
    created_at = all_rows(engine)[0].created_at

    assert column_type == "timestamp with time zone"
    assert created_at.utcoffset() is not None


# --- the two limit windows ---


def test_today_counts_from_karachi_midnight_and_skips_null_costs(engine):
    add_row(engine, KARACHI_MIDNIGHT - timedelta(seconds=1), cost=5.0)  # yesterday in Karachi
    add_row(engine, KARACHI_MIDNIGHT, cost=0.10)  # the first moment of today
    add_row(engine, KARACHI_MIDNIGHT + timedelta(hours=4), cost=None)  # timed out: unknown
    add_row(engine, NOON_UTC - timedelta(hours=1), cost=0.20)

    spent, _, _ = usage_at(engine, NOON_UTC)

    assert spent == pytest.approx(0.30)


def test_daily_cap_through_reserve(engine):
    today = start_of_day_karachi(db_now(engine))
    add_row(engine, today - timedelta(seconds=1), cost=5.0)  # yesterday: not counted
    add_row(engine, today, cost=0.50)

    allowed = PostgresLogStore(cap_usd=0.60, max_calls=1_000, engine=engine)
    allowed.reserve("gemini", "gemini-3.8-flash")
    with pytest.raises(LimitReached) as caught:
        PostgresLogStore(cap_usd=0.50, max_calls=1_000, engine=engine).reserve(
            "gemini", "gemini-3.8-flash"
        )

    assert caught.value.kind == "daily_cap"
    assert len(all_rows(engine)) == 3  # the refused call wrote nothing


def test_calls_in_the_last_60_seconds(engine):
    add_row(engine, NOON_UTC - timedelta(seconds=61))
    add_row(engine, NOON_UTC - timedelta(seconds=60))  # exactly 60 s old: outside
    add_row(engine, NOON_UTC - timedelta(seconds=59))
    add_row(engine, NOON_UTC - timedelta(seconds=1))

    _, calls, oldest = usage_at(engine, NOON_UTC)

    assert calls == 2
    assert oldest == NOON_UTC - timedelta(seconds=59)


def test_per_minute_limit_through_reserve(engine):
    now = db_now(engine)
    add_row(engine, now - timedelta(seconds=59))
    add_row(engine, now - timedelta(seconds=1))

    with pytest.raises(LimitReached) as caught:
        PostgresLogStore(cap_usd=1_000.0, max_calls=2, engine=engine).reserve(
            "gemini", "gemini-3.8-flash"
        )
    PostgresLogStore(cap_usd=1_000.0, max_calls=3, engine=engine).reserve(
        "gemini", "gemini-3.8-flash"
    )

    assert caught.value.kind == "per_minute"
    assert 1 <= caught.value.retry_after_s <= 2  # until the 59-s-old call turns 60 s


# --- concurrency and the lock ---


def test_50_simultaneous_reserves_with_a_limit_of_10_give_exactly_10(engine):
    store = PostgresLogStore(cap_usd=1_000.0, max_calls=10, engine=engine)
    start_together = threading.Barrier(50)

    def one_request(_):
        start_together.wait()
        try:
            store.reserve("gemini", "gemini-3.8-flash")
            return "reserved"
        except LimitReached as limit:
            return limit.kind

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(one_request, range(50)))

    assert results.count("reserved") == 10
    assert results.count("per_minute") == 40
    assert len(all_rows(engine)) == 10


def test_lock_held_elsewhere_gives_unavailable_within_the_timeout(engine):
    store = PostgresLogStore(**NO_LIMITS, engine=engine, timeout_s=1.0)
    with engine.connect() as holder:
        holder.begin()
        holder.execute(select(func.pg_advisory_xact_lock(RESERVE_LOCK_KEY)))

        started = time.monotonic()
        with pytest.raises(LogStoreUnavailable) as caught:
            store.reserve("gemini", "gemini-3.8-flash")
        waited = time.monotonic() - started

        holder.rollback()  # releases the lock

    assert str(caught.value) == "reserve failed: OperationalError"
    assert 0.9 <= waited < 3.0
    assert all_rows(engine) == []


def test_lock_is_free_again_after_a_refusal(engine):
    # A refused reserve rolls back, which must release the lock for the next one.
    store = PostgresLogStore(cap_usd=1_000.0, max_calls=1, engine=engine, timeout_s=1.0)
    store.reserve("gemini", "gemini-3.8-flash")
    with pytest.raises(LimitReached):
        store.reserve("gemini", "gemini-3.8-flash")

    PostgresLogStore(**NO_LIMITS, engine=engine, timeout_s=1.0).reserve(
        "claude", "claude-haiku-5-5"
    )

    assert len(all_rows(engine)) == 2


# --- finish ---


def test_finish_changes_only_its_own_row(engine):
    store = PostgresLogStore(**NO_LIMITS, engine=engine)
    ids = [store.reserve("gemini", "gemini-3.8-flash") for _ in range(3)]
    before = all_rows(engine)

    store.finish(ids[1], outcome="ok", latency_ms=4210, input_tokens=2000,
                 output_tokens=1000, cost_usd=0.00525)

    after = all_rows(engine)
    assert after[0] == before[0]
    assert after[2] == before[2]
    assert after[2].outcome == "started" and after[2].cost_usd is None
    finished = after[1]
    assert (finished.outcome, finished.latency_ms, finished.input_tokens,
            finished.output_tokens) == ("ok", 4210, 2000, 1000)
    assert finished.cost_usd == Decimal("0.005250")
    assert finished.created_at == before[1].created_at


def test_finish_of_an_unknown_row_raises_key_error(engine):
    with pytest.raises(KeyError):
        PostgresLogStore(**NO_LIMITS, engine=engine).finish(
            999, outcome="ok", latency_ms=1, input_tokens=1, output_tokens=1, cost_usd=None
        )
