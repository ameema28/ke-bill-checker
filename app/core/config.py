"""All settings of the app in one place.

Each value has a default and can be overridden by an environment variable of
the same name, which is how a hosting service configures the app.
Settings does NOT read the .env file by itself: on Vercel the values come from
the dashboard, and locally Docker passes them in with --env-file.
"""
from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Neon Postgres connection string (the pooled "-pooler" host). Optional:
    # the app starts and /health works without it. It holds a password, so it
    # is never logged or printed (app/core/database.py).
    DATABASE_URL: str | None = None

    # --- AI services that read the bill (F2, ADR-018) ---
    # SecretStr: printing the settings shows "**********", never the key.
    # A provider without a key is skipped, so the app works with Gemini only.
    GEMINI_API_KEY: SecretStr | None = None
    ANTHROPIC_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = "gemini-3.8-flash"
    CLAUDE_MODEL: str = "claude-haiku-5-5"
    # Upper limit for one reply, thinking included, so one call has a known
    # maximum cost.
    MAX_OUTPUT_TOKENS: int = 8000

    # --- Time budget (seconds) ---
    EXTRACT_TRY_TIMEOUT_S: float = 20  # one call to one provider
    EXTRACT_TOTAL_TIMEOUT_S: float = 60  # the whole chain, retries and fallback included
    EXTRACT_MIN_TRY_S: float = 10  # no try starts with less time than this left

    # --- Spending limits (checked before every call) ---
    DAILY_COST_CAP_USD: float = 0.50  # from 00:00 Asia/Karachi
    MAX_CALLS_PER_MINUTE: int = 10  # all users together

    # A KE bill is one or two pages; more pages cost more and are not a bill.
    MAX_PDF_PAGES: int = 3

    # Shown by /health. 0.3.0 = first Vercel deployment; 0.4.0 = AI reads the bill (F2);
    # 0.5.0 = correction form and arithmetic checks (F3).
    # 0.6.0 = official rate checks R1, R2 and expected vs charged (F4).
    # 0.7.0 = the page in 4 steps, personal details covered in the browser (F6).
    # 0.8.0 = a ready message to K-Electric from the flagged checks, and a general one (F5).
    # 0.9.0 = the new look: a bar with the 4 steps, two columns on a laptop, a coloured result (style only).
    APP_VERSION: str = "0.9.0"
    # 4 MB (4 * 1024 * 1024). Vercel refuses request bodies over 4.5 MB with its
    # own reply before our code runs; 4 MB + 64 KB multipart room stays below
    # that, so users get our clear message instead (ADR-017).
    MAX_UPLOAD_BYTES: int = 4_194_304
    LOG_LEVEL: str = "INFO"

    @field_validator("GEMINI_API_KEY", "ANTHROPIC_API_KEY", mode="before")
    @classmethod
    def blank_key_means_no_key(cls, value):
        """An empty variable (e.g. "GEMINI_API_KEY=" in a file) counts as no key.

        Example: "" -> None, "  " -> None, "abc" -> "abc" (stored as SecretStr).
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value
