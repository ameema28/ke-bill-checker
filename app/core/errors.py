"""One error shape for the whole app: {"error": {"code", "message"}}.

Without these handlers FastAPI would answer different failures in different
shapes, and an unexpected bug would give a plain-text reply.
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.models.api import ErrorBody, ErrorDetail


class AppError(Exception):
    """An expected problem, such as an empty file, that we explain to the user."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        # Extra reply headers, e.g. {"Retry-After": "120"} on a 429, which
        # tells the caller how many seconds to wait before trying again.
        self.headers = headers or {}


def error_response(code: str, message: str, status_code: int) -> JSONResponse:
    """Build the JSON reply used for every error."""
    body = ErrorBody(error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status_code, content=body.model_dump())


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    response = error_response(error.code, error.message, error.status_code)
    response.headers.update(error.headers)
    return response


async def handle_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # The details in `error` repeat what the caller sent, so we do not pass
    # them on: a fixed sentence cannot leak anything.
    return error_response(
        "invalid_request",
        "The request is missing something. Send the bill in a form field named 'file'.",
        422,
    )


async def handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
    # Raised by the framework itself: unknown address (404), wrong method
    # (405), or an upload form it cannot read (400).
    response = error_response("http_error", str(error.detail), error.status_code)
    if error.headers:
        # For example, a 405 reply must still say which methods are allowed.
        response.headers.update(error.headers)
    return response


async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    # Our bug. The user gets no details; the server console shows the traceback.
    return error_response(
        "internal_error", "Something went wrong on our side. Please try again.", 500
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
