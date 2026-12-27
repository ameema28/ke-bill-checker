"""Bill routes. Nothing they receive is saved or logged.

POST /api/v1/bills/upload  (F1): checks size and type, reads nothing.
POST /api/v1/bills/extract (F2): the same checks, then the AI reads the bill.
POST /api/v1/bills/check   (F3, F4): the corrected figures as JSON -> report
                                 or refusal. No AI, no database; rates from
                                 the tariff file loaded at start-up.
POST /api/v1/bills/complaint (F5): the same figures -> a message to K-Electric
                                 about the flagged checks. No AI, no database.

The routes stay thin: the rules live in app/services (upload.py,
extraction.py, checks.py, complaint.py).
"""
import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request, UploadFile

from app.core.errors import AppError, unsafe_number_message
from app.core.paths import CHECK_PATH, COMPLAINT_PATH, EXTRACT_PATH, UPLOAD_PATH
from app.models.api import (
    BillRead,
    CheckRefusal,
    CheckReply,
    CheckReport,
    CheckRequest,
    ComplaintReply,
    ErrorBody,
    UploadAccepted,
    find_unsafe_number,
)
from app.services import upload
from app.services.checks import find_refusal, run_checks
from app.services.complaint import write_draft
from app.services.extraction import build_providers, extract
from app.services.providers.base import Provider
from app.services.tariff import TariffBook
from app.services.usage_log import LogStore

router = APIRouter()

# Listed so that /docs shows which errors a caller can get.
ERROR_RESPONSES = {code: {"model": ErrorBody} for code in (400, 411, 413, 415, 422, 500)}
EXTRACT_ERROR_RESPONSES = {
    code: {"model": ErrorBody} for code in (400, 411, 413, 415, 422, 429, 500, 503)
}
CHECK_ERROR_RESPONSES = {code: {"model": ErrorBody} for code in (411, 413, 422, 500)}


# --- dependencies: tests replace these with fakes (app.dependency_overrides) ---


def get_providers(request: Request) -> list[Provider]:
    """The AI services to try, in order. One without a key is left out.

    Building them loads no SDK; that happens inside each call.
    """
    return build_providers(request.app.state.settings)


def get_log_store(request: Request) -> LogStore:
    """The request log on Postgres, which also enforces the spending limits.

    Imported here, not at the top: importing app.main must not load
    SQLAlchemy (tests/unit/test_cold_start.py). Making the store does not
    connect; the first reserve() does, and a database problem there becomes
    503 database_unavailable before any AI call.
    """
    from app.services.postgres_log import PostgresLogStore

    return PostgresLogStore.from_settings(request.app.state.settings)


def get_tariffs(request: Request) -> TariffBook:
    """The official tariff file, read and checked once when the app started."""
    return request.app.state.tariffs


# --- shared checks ---


async def read_checked_file(request: Request, file: UploadFile) -> tuple[bytes, str]:
    """Read the upload into memory and apply the F1 rules. Returns (bytes, file type).

    Raises AppError: empty (400), too large (413), unsupported type (415).
    Example: a 200 KB PNG -> (b"\\x89PNG...", "png")
    """
    data = await file.read()
    # request.state is read by the logging middleware. Set the size before
    # the checks, so that refused files also show their size in the log.
    request.state.size_bytes = len(data)

    # Second guard: the middleware only saw the size the caller *declared*
    # for the whole request; this is the real size of the file.
    upload.check_size(len(data), request.app.state.settings.MAX_UPLOAD_BYTES)

    file_type = upload.require_supported_type(data)
    request.state.file_type = file_type
    return data, file_type


def refuse_or_check(corrected: CheckRequest, tariffs: TariffBook) -> CheckReport | CheckRefusal:
    """The steps that /check and /complaint share, so both see the same result.

    Order: unsafe numbers (422), refusal, a KE bill without figures (422),
    then the checks. Raises AppError for the two 422 cases.
    Examples: dev-09 -> a report with R1 "warn"; a time-of-use bill -> a
    refusal with reason "tou".
    """
    unsafe_at = find_unsafe_number(corrected)
    if unsafe_at is not None:
        raise AppError("invalid_request", unsafe_number_message(unsafe_at), 422)

    refusal = find_refusal(corrected.document_type, corrected.bill)
    if refusal is not None:
        return refusal

    if corrected.bill is None:
        raise AppError(
            "invalid_request",
            "Bill is missing. A K-Electric bill needs its figures to be checked.",
            422,
        )
    return run_checks(corrected.bill, tariffs)


# --- routes ---


@router.post(UPLOAD_PATH, response_model=UploadAccepted, responses=ERROR_RESPONSES)
async def upload_bill(request: Request, file: UploadFile) -> UploadAccepted:
    try:
        data, file_type = await read_checked_file(request, file)
        return UploadAccepted(accepted=True, file_type=file_type, size_bytes=len(data))
    finally:
        # Frees the upload's memory, also when a check above raised an error.
        await file.close()


@router.post(EXTRACT_PATH, response_model=BillRead, responses=EXTRACT_ERROR_RESPONSES)
async def read_bill(
    request: Request,
    file: UploadFile,
    providers: Annotated[list[Provider], Depends(get_providers)],
    store: Annotated[LogStore, Depends(get_log_store)],
) -> BillRead:
    """Read the billing figures from a KE bill with AI.

    Every check that costs nothing runs first, so a file we would refuse
    never reaches a paid AI call. Errors: see extraction.py (429, 503).
    """
    settings = request.app.state.settings
    try:
        data, file_type = await read_checked_file(request, file)
        if file_type == "pdf":
            # pypdf is plain Python and can take a moment on a big PDF; a worker
            # thread keeps the server answering other requests meanwhile.
            await asyncio.to_thread(upload.check_pdf_pages, data, settings.MAX_PDF_PAGES)
        extraction = await extract(data, file_type, providers, store, settings)
    finally:
        await file.close()

    return BillRead(
        document_type=extraction.result.document_type,
        bill=extraction.result.bill,
        read_by=extraction.read_by,
    )


@router.post(CHECK_PATH, response_model=CheckReply, responses=CHECK_ERROR_RESPONSES)
def check_bill(
    corrected: CheckRequest,
    tariffs: Annotated[TariffBook, Depends(get_tariffs)],
) -> CheckReply:
    """Check a bill the user has corrected: arithmetic (F3, ADR-019) and rates (F4, ADR-020).

    The page sends the figures it got from /extract, after the user's
    corrections. Nothing is stored, so "check again" just sends them again.
    A plain def (not async): the checks are quick CPU work, and FastAPI runs
    a plain def in a worker thread.
    Order of the steps: see refuse_or_check.
    """
    return refuse_or_check(corrected, tariffs)


@router.post(COMPLAINT_PATH, response_model=ComplaintReply, responses=CHECK_ERROR_RESPONSES)
def write_complaint(
    corrected: CheckRequest,
    tariffs: Annotated[TariffBook, Depends(get_tariffs)],
) -> ComplaintReply:
    """Write a message to K-Electric about the flagged checks (F5, ADR-023).

    The caller sends the figures, never a list of findings: the checks run
    again here, so the message can only hold what they really flagged.
    Replies: "draft", "nothing_flagged" or "refused". Nothing is stored.
    """
    checked = refuse_or_check(corrected, tariffs)
    if isinstance(checked, CheckRefusal):
        return checked
    return write_draft(corrected.bill, checked)
