"""One error shape for the whole app: {"error": {"code", "message"}}.

Without these handlers FastAPI would answer different failures in different
shapes, and an unexpected bug would give a plain-text reply.
"""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.paths import CORRECTED_BILL_PATHS, FILE_PATHS
from app.models.api import FIELD_WORDS, ErrorBody, ErrorDetail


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


# Fields written as a short month, e.g. "Sep-26" (bill month, usage history month).
MONTH_FIELDS = frozenset({"bill_month", "month"})


def describe_location(location: tuple) -> str:
    """Name a field in plain words, from where Pydantic says it is.

    Only words from FIELD_WORDS and row numbers are used, so nothing the
    caller typed can come back in the reply. Rows are counted from 1.
    Examples:
        ("body", "bill", "charge_rows", 1, "rate") -> "Charges, row 2: rate"
        ("bill", "bill_month")                    -> "Bill month"
        ("document_type",)                        -> "Document type"
    """
    names = [part for part in location if part != "body"]
    if len(names) > 1 and names[0] == "bill":
        names = names[1:]  # every field is in the bill; saying so adds nothing
    pieces = []
    for part in names:
        if isinstance(part, int):
            if pieces:
                pieces[-1] += f", row {part + 1}"
        else:
            # A name we do not know is never repeated: it could be anything.
            pieces.append(FIELD_WORDS.get(part, "a field"))
    return ": ".join(pieces) if pieces else "The request"


def check_request_message(errors: list[dict]) -> str:
    """The 422 sentence for POST /check and /complaint, about the first problem found.

    Uses only each error's type and location, never its input or message,
    which repeat the value that was sent.
    Examples:
        rate "abc" on the 2nd charge row -> "Charges, row 2: rate is not valid. ..."
        an unknown key "cnic" at the top -> "The request has a field we do not accept."
    """
    first = errors[0] if errors else {}
    kind = first.get("type", "")
    location = tuple(first.get("loc", ()))
    if kind == "json_invalid":
        return "The request is not valid JSON."
    if location in ((), ("body",)):
        return "The request must be a JSON object with document_type and bill."
    if kind == "extra_forbidden":
        # The last part of the location is the unknown key itself: left out.
        parent = location[:-1]
        if parent in ((), ("body",)):
            return "The request has a field we do not accept."
        return f"The request has a field we do not accept (in {describe_location(parent)})."
    if location[-1] in MONTH_FIELDS:
        # The one format people cannot guess: say it.
        if kind == "missing":
            return f"{describe_location(location)} is missing. Please write it like Sep-26."
        return f"{describe_location(location)} is not valid. Please write it like Sep-26."
    if kind == "missing":
        return f"{describe_location(location)} is missing."
    return f"{describe_location(location)} is not valid. Please correct it and try again."


def unsafe_number_message(location: tuple) -> str:
    """The 422 sentence for a NaN, infinite or far too large number (ADR-019).

    Example: ("bill", "charge_rows", 1, "rate")
        -> "Charges, row 2: rate is not a usable number. Please correct it and try again."
    """
    return f"{describe_location(location)} is not a usable number. Please correct it and try again."


async def handle_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # The details in `error` repeat what the caller sent, so we never pass
    # them on. The sentence depends on the route: the bill routes expect a
    # file, /check and /complaint expect JSON fields.
    path = request.url.path
    if path in CORRECTED_BILL_PATHS:
        message = check_request_message(error.errors())
    elif path in FILE_PATHS:
        message = "The request is missing something. Send the bill in a form field named 'file'."
    else:
        message = "The request is not valid."
    return error_response("invalid_request", message, 422)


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
