"""Checks the Alembic migration scripts without any database or network.

The tests that run migrations on a real Postgres are in tests/postgres/.
"""
from pathlib import Path

import dotenv
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.models.db import RequestLog

REPO_ROOT = Path(__file__).resolve().parents[2]

# Exactly these columns: no bill data, file name or IP address (ADR-018).
REQUEST_LOG_COLUMNS = {
    "id", "created_at", "provider", "model", "outcome",
    "latency_ms", "input_tokens", "output_tokens", "cost_usd",
}


def alembic_config() -> Config:
    return Config(str(REPO_ROOT / "alembic.ini"))


@pytest.fixture
def no_database_settings(monkeypatch):
    # A dry run must not need (or read) any connection string: the local .env
    # is switched off and the variables removed, so a test that passes here
    # proves the --sql command works without a password.
    def refuse_dotenv(*args, **kwargs):
        raise AssertionError("an offline migration must not read .env")

    monkeypatch.setattr(dotenv, "load_dotenv", refuse_dotenv)
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


def offline_sql(capsys, direction: str, target: str) -> str:
    getattr(command, direction)(alembic_config(), target, sql=True)
    return capsys.readouterr().out


def test_migrations_form_one_line_baseline_then_request_log():
    # Two heads would mean two branches of migrations that disagree.
    scripts = ScriptDirectory.from_config(alembic_config())

    assert scripts.get_heads() == ["0002"]
    assert scripts.get_revision("0002").down_revision == "0001"
    assert scripts.get_revision("0001").down_revision is None


def test_offline_upgrade_creates_request_log(no_database_settings, capsys):
    sql = offline_sql(capsys, "upgrade", "head")

    assert "CREATE TABLE alembic_version" in sql
    assert "CREATE TABLE request_log" in sql
    assert "id BIGINT GENERATED ALWAYS AS IDENTITY" in sql
    assert "created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in sql
    assert "provider VARCHAR(16) NOT NULL" in sql
    assert "model VARCHAR(64) NOT NULL" in sql
    assert "outcome VARCHAR(20) NOT NULL" in sql
    assert "latency_ms INTEGER" in sql
    assert "cost_usd NUMERIC(12, 6)" in sql
    assert "PRIMARY KEY (id)" in sql
    assert "CREATE INDEX ix_request_log_created_at ON request_log (created_at)" in sql
    assert "UPDATE alembic_version SET version_num='0002'" in sql


def test_offline_downgrade_drops_request_log(no_database_settings, capsys):
    sql = offline_sql(capsys, "downgrade", "0002:0001")

    assert "DROP INDEX ix_request_log_created_at" in sql
    assert "DROP TABLE request_log" in sql
    assert "UPDATE alembic_version SET version_num='0001'" in sql


def test_request_log_model_has_only_technical_columns():
    assert set(RequestLog.__table__.columns.keys()) == REQUEST_LOG_COLUMNS
