"""Connection to the Postgres database (Neon).

Nothing here connects, or even builds an engine, when the module is imported.
The engine is made on first use, so the app starts and /health answers even
when no database is configured or the database is asleep.
app.main does not import this module (a test checks it); the request log
(app/services/postgres_log.py) does.
"""
from collections.abc import Iterator
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import Settings

# Hosts where a local test database may run without TLS.
LOCAL_HOSTS = {"localhost", "127.0.0.1"}
CONNECT_TIMEOUT_S = 10


def to_sqlalchemy_url(url: str) -> str:
    """Turn a Postgres connection string into the form SQLAlchemy needs.

    - "postgres://" and "postgresql://" (what Neon gives) become
      "postgresql+psycopg://", which tells SQLAlchemy to use the psycopg 3 driver.
    - "sslmode=require" is added if missing, so the password never travels
      unencrypted. Local hosts are left alone (a test database has no TLS).
    - Any other kind of URL (e.g. sqlite) is returned unchanged.

    Example:
        to_sqlalchemy_url("postgresql://u:p@ep-x-pooler.neon.tech/db")
        -> "postgresql+psycopg://u:p@ep-x-pooler.neon.tech/db?sslmode=require"
    """
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql", "postgresql+psycopg"):
        return url

    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "sslmode" not in query and parts.hostname not in LOCAL_HOSTS:
        query["sslmode"] = "require"

    return urlunsplit(
        ("postgresql+psycopg", parts.netloc, parts.path, urlencode(query), parts.fragment)
    )


def build_engine(url: str) -> Engine:
    """Make an engine for this URL. Does not connect yet.

    NullPool: every session opens a fresh connection and closes it at the end.
    A serverless instance can be frozen or stopped between requests, so
    connections kept open in our process would go stale or leak. Neon's pooled
    host (PgBouncer) keeps the pool on the server side instead.
    """
    sqlalchemy_url = to_sqlalchemy_url(url)
    connect_args = {}
    if sqlalchemy_url.startswith("postgresql+psycopg"):
        # PgBouncer in transaction mode may send each statement to a different
        # server connection, so psycopg must not create server-side prepared
        # statements (None switches that off).
        connect_args["prepare_threshold"] = None
        # Give up on connecting after 10 s instead of waiting for the OS
        # (minutes). Neon wakes from sleep in a few seconds, so 10 s is enough;
        # longer means the database is really unreachable -> 503.
        connect_args["connect_timeout"] = CONNECT_TIMEOUT_S
    return create_engine(sqlalchemy_url, poolclass=NullPool, connect_args=connect_args)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """The app's engine, made on first call and then reused."""
    url = Settings().DATABASE_URL
    if not url:
        # Deliberately says nothing about the value: there is none to leak.
        raise RuntimeError("DATABASE_URL is not set, so the database cannot be used.")
    return build_engine(url)


def get_session() -> Iterator[Session]:
    """FastAPI dependency (from M2): one session per request, always closed."""
    with Session(get_engine()) as session:
        yield session
