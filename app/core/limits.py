"""Refuses too-large uploads before any of the body is read (ADR-013).

Starlette reads the whole body before our upload function runs, so a size
check inside that function alone would come too late.
"""
from app.core.errors import error_response

UPLOAD_PATH = "/api/v1/bills/upload"

# Content-Length counts the whole request: the file plus the multipart
# boundaries and part headers around it. This is the room left for those.
MULTIPART_OVERHEAD_BYTES = 65_536


class UploadSizeLimitMiddleware:
    """Plain ASGI middleware. It looks only at headers and never calls `receive`.

    (BaseHTTPMiddleware is avoided: plain ASGI makes it obvious that the body
    is not touched.)
    """

    def __init__(self, app, max_upload_bytes: int):
        self.app = app
        self.max_request_bytes = max_upload_bytes + MULTIPART_OVERHEAD_BYTES

    async def __call__(self, scope, receive, send):
        is_upload = (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"] == UPLOAD_PATH
        )
        if not is_upload:
            await self.app(scope, receive, send)
            return

        rejection = reject_oversized_upload(scope, self.max_request_bytes)
        if rejection is not None:
            await rejection(scope, receive, send)
            return

        await self.app(scope, receive, send)


def reject_oversized_upload(scope, max_request_bytes: int):
    """Return an error reply if the declared size is missing or too big, else None."""
    # ASGI gives header names and values as lower-case bytes.
    headers = dict(scope["headers"])
    content_length = headers.get(b"content-length", b"")

    # Without a number we cannot know the size in advance, so we ask for one.
    if not content_length.isdigit():
        return error_response(
            "length_required", "The upload must state its size (Content-Length).", 411
        )
    if int(content_length) > max_request_bytes:
        return error_response(
            "file_too_large", "The file is too large. The limit is 5 MB.", 413
        )
    return None
