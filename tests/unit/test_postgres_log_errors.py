"""PostgresLogStore without a database: every failure becomes LogStoreUnavailable.

No connection is ever opened here: the engine is missing or a stand-in that
fails like a real one. The behaviour on a real Postgres is tested in
tests/postgres/.
"""
import logging

import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import get_engine
from app.services.postgres_log import PostgresLogStore
from app.services.usage_log import LogStoreUnavailable

SECRET_URL = "postgresql://neondb_owner:S3CRET-PASSWORD@ep-x-pooler.neon.tech/neondb"
FINISH_VALUES = dict(outcome="ok", latency_ms=1, input_tokens=1, output_tokens=1, cost_usd=0.1)


class UnreachableEngine:
    """Fails like an engine whose server cannot be reached.

    The driver's message deliberately contains the connection string, to
    prove it never travels further.
    """

    def _fail(self):
        raise OperationalError("SELECT 1", {}, Exception(f"could not connect to {SECRET_URL}"))

    def connect(self):
        self._fail()

    def begin(self):
        self._fail()


@pytest.fixture(autouse=True)
def fresh_engine_cache():
    get_engine.cache_clear()
    yield
    get_engine.cache_clear()


def assert_says_nothing_secret(exc: BaseException):
    assert "S3CRET" not in str(exc)
    assert "neon.tech" not in str(exc)
    # "raise ... from None": the original error (with the URL) is not shown
    # as the cause in a traceback.
    assert exc.__cause__ is None
    assert exc.__suppress_context__ is True


def test_missing_database_url_means_unavailable(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    store = PostgresLogStore(cap_usd=0.5, max_calls=10)

    with pytest.raises(LogStoreUnavailable) as caught:
        store.reserve("gemini", "gemini-3.8-flash")

    assert "RuntimeError" in str(caught.value)


def test_connection_error_while_reserving_is_unavailable_without_the_url(caplog):
    caplog.set_level(logging.DEBUG)
    store = PostgresLogStore(cap_usd=0.5, max_calls=10, engine=UnreachableEngine())

    with pytest.raises(LogStoreUnavailable) as caught:
        store.reserve("gemini", "gemini-3.8-flash")

    assert str(caught.value) == "reserve failed: OperationalError"
    assert_says_nothing_secret(caught.value)
    assert "S3CRET" not in caplog.text


def test_connection_error_while_finishing_is_unavailable_without_the_url():
    store = PostgresLogStore(cap_usd=0.5, max_calls=10, engine=UnreachableEngine())

    with pytest.raises(LogStoreUnavailable) as caught:
        store.finish(1, **FINISH_VALUES)

    assert str(caught.value) == "finish failed: OperationalError"
    assert_says_nothing_secret(caught.value)


def test_unparseable_url_does_not_leak_into_the_error(monkeypatch):
    # SQLAlchemy's own message for a bad URL repeats the whole string.
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:S3CRET@neon.tech:notaport/db")
    store = PostgresLogStore(cap_usd=0.5, max_calls=10)

    with pytest.raises(LogStoreUnavailable) as caught:
        store.reserve("gemini", "gemini-3.8-flash")

    assert_says_nothing_secret(caught.value)


def test_limits_come_from_the_settings():
    store = PostgresLogStore.from_settings(
        Settings(DAILY_COST_CAP_USD=0.25, MAX_CALLS_PER_MINUTE=3)
    )

    assert (store.cap_usd, store.max_calls, store.timeout_s) == (0.25, 3, 5.0)
