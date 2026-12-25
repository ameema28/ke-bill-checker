"""Alembic runs this file for every migration command.

It finds the database from the environment and hands Alembic our table
definitions (Base.metadata). Run from the laptop only, never on Vercel.
"""
import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv

from app.core.database import build_engine
from app.models.db import Base

config = context.config
if config.config_file_name is not None:
    # disable_existing_loggers=False: by default fileConfig silences every
    # logger already created, which would switch off our request log when
    # migrations run inside the test process.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Alembic compares this with the database when generating a new revision.
target_metadata = Base.metadata


def migration_url() -> str:
    """The connection string to migrate. Never printed: it holds a password.

    Neon's direct (unpooled) host is preferred for migrations; the pooled host
    (DATABASE_URL, used by the app) is the fallback.
    """
    # Reads the local .env file. Real environment variables win over it.
    load_dotenv()
    url = os.environ.get("DATABASE_URL_UNPOOLED") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "Set DATABASE_URL_UNPOOLED (or DATABASE_URL) in .env before running Alembic."
        )
    return url


def run_migrations_offline() -> None:
    """'alembic upgrade head --sql': print the SQL instead of running it.

    Only the SQL dialect is needed, not a database: no connection string is
    read (not even .env), so a dry run never touches a password.
    """
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """'alembic upgrade head': connect and change the database."""
    # Same engine settings as the app (driver, TLS, NullPool).
    engine = build_engine(migration_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
