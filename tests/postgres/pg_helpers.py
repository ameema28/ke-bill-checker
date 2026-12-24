"""Helpers for the Postgres tests: local-only check, migrations, the DB clock."""
import os
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import dotenv
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from app.core.database import LOCAL_HOSTS

REPO_ROOT = Path(__file__).resolve().parents[2]
# libpq lets these query options send the connection somewhere else.
HOST_OVERRIDES = {"host", "hostaddr", "service"}


def cannot_run(reason: str):
    """Skip on a PC; fail where POSTGRES_TESTS_REQUIRED=1 (CI)."""
    if os.environ.get("POSTGRES_TESTS_REQUIRED") == "1":
        pytest.fail(f"Postgres tests are required here but cannot run: {reason}", pytrace=False)
    pytest.skip(reason)


def is_local_only(url: str) -> bool:
    """True only for a database on this machine.

    Examples:
        "postgresql://u:p@localhost:5432/t"                  -> True
        "postgresql://u:p@ep-x-pooler.neon.tech/neondb"      -> False
        "postgresql://u:p@localhost/t?host=ep-x.neon.tech"   -> False
    """
    parts = urlsplit(url)
    overrides = HOST_OVERRIDES & {key for key, _ in parse_qsl(parts.query)}
    return parts.hostname in LOCAL_HOSTS and not overrides


def run_alembic(url: str, direction: str, target: str) -> None:
    """Run a real migration on the test database through migrations/env.py."""
    with pytest.MonkeyPatch.context() as patch:
        # env.py must see the test URL only: no .env file, no real DATABASE_URL.
        patch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
        patch.setenv("DATABASE_URL_UNPOOLED", url)
        patch.delenv("DATABASE_URL", raising=False)
        getattr(command, direction)(Config(str(REPO_ROOT / "alembic.ini")), target)


def db_now(engine):
    """The database's own clock (the one reserve() uses)."""
    with engine.connect() as conn:
        return conn.execute(select(func.clock_timestamp())).scalar_one()
