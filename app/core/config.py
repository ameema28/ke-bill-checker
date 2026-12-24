"""All settings of the app in one place.

Each value has a default and can be overridden by an environment variable of
the same name, which is how a hosting service configures the app.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # No API keys here yet: F1 calls no outside service.

    # Neon Postgres connection string (the pooled "-pooler" host). Optional:
    # the app starts and /health works without it. It holds a password, so it
    # is never logged or printed. Used from M2 (app/core/database.py).
    DATABASE_URL: str | None = None

    APP_VERSION: str = "0.3.0"  # shown by /health; 0.3.0 = first Vercel deployment
    # 4 MB (4 * 1024 * 1024). Vercel refuses request bodies over 4.5 MB with its
    # own reply before our code runs; 4 MB + 64 KB multipart room stays below
    # that, so users get our clear message instead (ADR-017).
    MAX_UPLOAD_BYTES: int = 4_194_304
    LOG_LEVEL: str = "INFO"
