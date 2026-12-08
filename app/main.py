"""Builds the web application and connects its parts.

A factory function (instead of building everything at import time) lets each
test create its own fresh app, with its own settings if needed.
"""
from fastapi import FastAPI

from app.api import health
from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.core.logging import RequestLogMiddleware, configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()

    configure_logging(settings.LOG_LEVEL)

    app = FastAPI(title="KE Bill Checker (unofficial)", version=settings.APP_VERSION)
    # Stored on the app so that routes can read the same settings.
    app.state.settings = settings

    app.add_middleware(RequestLogMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)

    return app


# The server is started with "uvicorn app.main:app", which looks for this name.
app = create_app()
