"""Checks the Alembic migration scripts without any database or network."""
from pathlib import Path

import dotenv
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

REPO_ROOT = Path(__file__).resolve().parents[2]
FAKE_URL = "postgresql://user:pw@ep-example.ap-southeast-1.aws.neon.tech/neondb"


def alembic_config() -> Config:
    return Config(str(REPO_ROOT / "alembic.ini"))


def test_migrations_have_one_head_the_baseline():
    # Two heads would mean two branches of migrations that disagree.
    scripts = ScriptDirectory.from_config(alembic_config())

    assert scripts.get_heads() == ["0001"]
    assert scripts.get_revision("0001").down_revision is None


def test_offline_upgrade_produces_sql_without_connecting(monkeypatch, capsys):
    # Offline mode ("--sql") only prints SQL, so this runs env.py and the
    # baseline without a database. The local .env file is not read: tests
    # must not depend on (or load) anyone's real settings.
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", FAKE_URL)
    monkeypatch.setenv("DATABASE_URL", FAKE_URL)

    command.upgrade(alembic_config(), "head", sql=True)

    sql = capsys.readouterr().out
    assert "CREATE TABLE alembic_version" in sql
    assert "INSERT INTO alembic_version (version_num) VALUES ('0001')" in sql
