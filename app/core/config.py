"""All settings of the app in one place.

Each value has a default and can be overridden by an environment variable of
the same name, which is how a hosting service configures the app.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # No API keys here yet: F1 calls no outside service.
    APP_VERSION: str = "0.2.0"  # shown by /health; 0.2.0 = first deployed version
    MAX_UPLOAD_BYTES: int = 5_242_880  # 5 MB (5 * 1024 * 1024)
    LOG_LEVEL: str = "INFO"
