"""Refuses too-large requests before any of the body is read (ADR-013, ADR-019).

Starlette reads the whole body before our route function runs, so a size
check inside that function alone would come too late.
"""
from dataclasses import dataclass

from app.core.errors import error_response
# The paths live in paths.py; other modules may also import them from here.
from app.core.paths import (  # noqa: F401 (some are re-exported for callers)
    CHECK_PATH,
    CORRECTED_BILL_PATHS,
    EXTRACT_PATH,
    UPLOAD_PATH,
)

# Content-Length counts the whole request: the file plus the multipart
# boundaries and part headers around it. This is the room left for those.
MULTIPART_OVERHEAD_BYTES = 65_536

# A corrected bill as JSON is about 3 KB; 64 KB leaves room for many extra
# rows but stops anyone from sending megabytes of JSON to be parsed.
CHECK_MAX_BYTES = 65_536


def megabytes(size_bytes: int) -> str:
    """Write a byte count as megabytes for people to read.

    Examples:
        megabytes(4_194_304) -> "4"
        megabytes(1_572_864) -> "1.5"
    """
    return f"{size_bytes / (1024 * 1024):g}"


def too_large_message(max_upload_bytes: int) -> str:
    """The one sentence used for every "file too large" reply.

    Built from the setting, so the text can never disagree with the real limit.
    Example: too_large_message(4_194_304) -> "The file is too large. The limit is 4 MB."
    """
    return f"The file is too large. The limit is {megabytes(max_upload_bytes)} MB."


@dataclass(frozen=True)
class SizeRule:
    """The size limit of one path and the sentences used when it is broken."""

    max_request_bytes: int
    too_large_code: str
    too_large_message: str
    length_required_message: str


def size_rules(max_upload_bytes: int) -> dict[str, SizeRule]:
    """The limit for every path that receives a body.

    A new route with a body must be added here, or a huge body would be read
    before anything refuses it.
    Example: size_rules(4_194_304)[CHECK_PATH].max_request_bytes -> 65536
    """
    bill_file = SizeRule(
        max_request_bytes=max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
        too_large_code="file_too_large",
        too_large_message=too_large_message(max_upload_bytes),
        length_required_message="The upload must state its size (Content-Length).",
    )
    # These requests carry no file, so their sentences do not mention one.
    corrected_bill = SizeRule(
        max_request_bytes=CHECK_MAX_BYTES,
        too_large_code="request_too_large",
        too_large_message=f"The request is too large. The limit is {CHECK_MAX_BYTES // 1024} KB.",
        length_required_message="The request must state its size (Content-Length).",
    )
    rules = {UPLOAD_PATH: bill_file, EXTRACT_PATH: bill_file}
    rules.update({path: corrected_bill for path in CORRECTED_BILL_PATHS})
    return rules


class RequestSizeLimitMiddleware:
    """Plain ASGI middleware. It looks only at headers and never calls `receive`.

    (BaseHTTPMiddleware is avoided: plain ASGI makes it obvious that the body
    is not touched.)
    """

    def __init__(self, app, max_upload_bytes: int):
        self.app = app
        self.rules = size_rules(max_upload_bytes)

    async def __call__(self, scope, receive, send):
        rule = None
        if scope["type"] == "http" and scope["method"] == "POST":
            rule = self.rules.get(scope["path"])
        if rule is None:
            await self.app(scope, receive, send)
            return

        rejection = reject_oversized_request(scope, rule)
        if rejection is not None:
            await rejection(scope, receive, send)
            return

        await self.app(scope, receive, send)


def reject_oversized_request(scope, rule: SizeRule):
    """Return an error reply if the declared size is missing or too big, else None."""
    # ASGI gives header names and values as lower-case bytes.
    headers = dict(scope["headers"])
    content_length = headers.get(b"content-length", b"")

    # Without a number we cannot know the size in advance, so we ask for one.
    if not content_length.isdigit():
        return error_response("length_required", rule.length_required_message, 411)
    if int(content_length) > rule.max_request_bytes:
        return error_response(rule.too_large_code, rule.too_large_message, 413)
    return None
