"""Writes one log line for every request.

The line holds only technical facts. File contents and file names are never
logged, because a bill is private.
"""
import logging
import time
import uuid

# Our own named logger: setting its level does not switch on the debug output
# of other libraries, which could include parts of an upload.
logger = logging.getLogger("ke_bill_checker")


def configure_logging(log_level: str) -> None:
    logger.setLevel(log_level.upper())
    # Our lines also travel up to the parent loggers' handlers. On Vercel the
    # platform puts a handler on the root logger, so adding our own as well
    # printed every line twice (seen in live check 15, 25 Dec 2026).
    # hasHandlers() looks at this logger AND its parents, so we add ours only
    # when nobody would print the line (e.g. plain uvicorn on a laptop). It
    # also stops a second handler when create_app() runs again (each test).
    # We do not set propagate = False: pytest's caplog listens on the root.
    if not logger.hasHandlers():
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)


class RequestLogMiddleware:
    """Plain ASGI middleware: it wraps the app and sees every request and reply.

    `scope` describes the request, `receive` reads the body, `send` writes the reply.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            # Server start-up and shutdown messages also pass through here.
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:8]
        started_at = time.perf_counter()
        # The upload route writes size and type into this dict (request.state),
        # so we can read them after the route has finished.
        state = scope.setdefault("state", {})
        # Stays 500 if the app crashes before it sends a status.
        status_code = 500

        async def send_and_remember_status(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_and_remember_status)
        finally:
            # `finally` so that a crashed request is logged too.
            latency_ms = (time.perf_counter() - started_at) * 1000
            line = (
                f"request_id={request_id} method={scope['method']} "
                f"path={scope['path']} status={status_code} latency_ms={latency_ms:.1f}"
            )
            if "size_bytes" in state:
                line += f" size_bytes={state['size_bytes']}"
            if "file_type" in state:
                line += f" file_type={state['file_type']}"
            logger.info(line)
