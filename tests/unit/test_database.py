"""Unit tests for the database scaffolding (app/core/database.py).

No test connects to a database: building an engine does not open a
connection, and the URLs below point nowhere real.
"""
import subprocess
import sys

import pytest
from sqlalchemy.pool import NullPool

from app.core import database
from app.core.database import build_engine, get_engine, to_sqlalchemy_url

FAKE_NEON = "postgresql://user:pw@ep-example-pooler.ap-southeast-1.aws.neon.tech/neondb"


def psycopg_can_load() -> bool:
    """False on machines where the driver's compiled part cannot load.

    Seen on Windows with Application Control, which blocks the DLL inside
    psycopg-binary. On Linux (CI, Vercel, Docker) it loads normally.
    """
    try:
        import psycopg  # noqa: F401
    except ImportError:
        return False
    return True


def fake_create_engine(url, **kwargs):
    """Stands in for SQLAlchemy's create_engine: returns what it was given."""
    return {"url": url, **kwargs}


@pytest.fixture(autouse=True)
def fresh_engine_cache():
    # get_engine remembers its first result; each test starts without one.
    get_engine.cache_clear()
    yield
    get_engine.cache_clear()


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_neon_url_gets_the_psycopg_driver_and_tls(scheme):
    url = FAKE_NEON.replace("postgresql", scheme, 1)

    assert to_sqlalchemy_url(url) == (
        "postgresql+psycopg://user:pw@ep-example-pooler.ap-southeast-1.aws.neon.tech"
        "/neondb?sslmode=require"
    )


def test_existing_query_options_are_kept():
    url = FAKE_NEON + "?sslmode=verify-full&channel_binding=require"

    converted = to_sqlalchemy_url(url)

    assert converted.startswith("postgresql+psycopg://")
    assert "sslmode=verify-full" in converted
    assert "sslmode=require" not in converted
    assert "channel_binding=require" in converted


def test_local_database_is_not_forced_to_use_tls():
    converted = to_sqlalchemy_url("postgresql://user:pw@localhost:5432/test")

    assert converted == "postgresql+psycopg://user:pw@localhost:5432/test"


def test_other_databases_are_left_unchanged():
    assert to_sqlalchemy_url("sqlite://") == "sqlite://"


def test_engine_uses_nullpool_no_prepared_statements_and_a_connect_timeout(monkeypatch):
    monkeypatch.setattr(database, "create_engine", fake_create_engine)

    arguments = build_engine(FAKE_NEON)

    assert arguments["url"].startswith("postgresql+psycopg://")
    assert arguments["poolclass"] is NullPool
    assert arguments["connect_args"] == {"prepare_threshold": None, "connect_timeout": 10}


@pytest.mark.skipif(not psycopg_can_load(), reason="psycopg driver cannot load here")
def test_real_engine_is_built_without_connecting():
    # Would fail (or hang) if building the engine opened a connection.
    engine = build_engine(FAKE_NEON)

    assert isinstance(engine.pool, NullPool)
    assert engine.dialect.driver == "psycopg"


def test_missing_database_url_gives_a_clear_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        get_engine()


def test_engine_is_made_once_and_reused(monkeypatch):
    monkeypatch.setattr(database, "create_engine", fake_create_engine)
    monkeypatch.setenv("DATABASE_URL", FAKE_NEON)

    assert get_engine() is get_engine()


def test_starting_the_app_does_not_load_the_database_code():
    # A fresh Python process, so imports made by other tests don't count.
    # Proves M1 cold starts pay nothing for SQLAlchemy and never touch Neon.
    check = "import sys, app.main; print('sqlalchemy' in sys.modules)"

    result = subprocess.run(
        [sys.executable, "-c", check], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "False"
