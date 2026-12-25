"""Builds the web application and connects its parts.

A factory function (instead of building everything at import time) lets each
test create its own fresh app, with its own settings if needed.
"""
from pathlib import Path

from fastapi import FastAPI
from starlette.formparsers import MultiPartParser

from app.api import bills, health, pages
from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.core.limits import MULTIPART_OVERHEAD_BYTES, RequestSizeLimitMiddleware
from app.core.logging import RequestLogMiddleware, configure_logging
from app.services.tariff import TARIFF_FILE, load_tariffs


def create_app(settings: Settings | None = None, tariff_file: Path | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()

    # The tariff file is read and checked once, here. A broken file raises
    # TariffFileError, so the app does not start with wrong rates (ADR-020).
    # tariff_file lets a test try a broken file; the app uses the real one.
    tariffs = load_tariffs(TARIFF_FILE if tariff_file is None else tariff_file)

    configure_logging(settings.LOG_LEVEL)

    # By default Starlette reads the whole body before our endpoint runs, and
    # moves any file part over 1 MB into a temporary file on disk. We promise
    # that bills are never written to disk, so the in-memory limit is set to the
    # biggest request the size gate lets through. Both come from the same
    # setting, so they cannot disagree.
    # This is a class attribute: it applies to the whole process, and the app
    # created last decides the value.
    # It relies on a Starlette internal; pinned in requirements.txt, re-check on upgrade.
    MultiPartParser.spool_max_size = (
        settings.MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES
    )

    app = FastAPI(title="KE Bill Checker (unofficial)", version=settings.APP_VERSION)
    # Stored on the app so that routes can read the same settings.
    app.state.settings = settings
    app.state.tariffs = tariffs

    # The middleware added last runs first. Logging goes last so that it also
    # records the requests that the size limit refuses.
    app.add_middleware(
        RequestSizeLimitMiddleware, max_upload_bytes=settings.MAX_UPLOAD_BYTES
    )
    app.add_middleware(RequestLogMiddleware)

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(bills.router)
    app.include_router(pages.router)

    return app


# The server is started with "uvicorn app.main:app", which looks for this name.
app = create_app()
