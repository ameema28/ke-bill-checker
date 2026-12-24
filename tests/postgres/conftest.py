"""Shared set-up for the tests that need a real Postgres (marker "postgres").

They use TEST_DATABASE_URL and nothing else: never DATABASE_URL, never .env.
Safety: the URL must point to localhost or 127.0.0.1, so these tests (which
drop and truncate tables) can never touch Neon.

Where they cannot run (no TEST_DATABASE_URL, or psycopg's DLL blocked as on
Amy's Windows PC) they skip. In CI, POSTGRES_TESTS_REQUIRED=1 turns that skip
into a failure, so a broken CI set-up cannot hide them.
"""
import os

import pytest
from sqlalchemy import text

from app.core.database import build_engine
from tests.postgres.pg_helpers import cannot_run, is_local_only, run_alembic


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        cannot_run("TEST_DATABASE_URL is not set")
    if not is_local_only(url):
        # Never prints the URL: it holds a password.
        pytest.fail(
            "TEST_DATABASE_URL must point to localhost or 127.0.0.1 "
            "(these tests drop tables; they must never reach Neon).",
            pytrace=False,
        )
    try:
        import psycopg  # noqa: F401
    except ImportError:
        cannot_run("psycopg driver cannot load here")
    return url


@pytest.fixture(scope="session")
def migrated_engine(test_database_url):
    """An engine on a test database migrated from empty to head."""
    run_alembic(test_database_url, "downgrade", "base")
    run_alembic(test_database_url, "upgrade", "head")
    engine = build_engine(test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def engine(migrated_engine):
    """The migrated engine with an empty request_log."""
    with migrated_engine.begin() as conn:
        conn.execute(text("TRUNCATE request_log RESTART IDENTITY"))
    return migrated_engine
