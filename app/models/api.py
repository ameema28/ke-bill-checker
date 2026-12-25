"""Request and response models of the API.

FastAPI checks our own replies against these and lists them at /docs, so the
shape a caller receives cannot drift by accident.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas import BillRecord, DocumentType, ExtractionResult


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


class UploadAccepted(BaseModel):
    accepted: Literal[True]
    file_type: Literal["jpeg", "png", "pdf"]
    size_bytes: int


class BillRead(BaseModel):
    """Reply of POST /api/v1/bills/extract.

    bill is null unless document_type is "ke_bill" (another company's bill, or
    not a bill). read_by names the AI service that read it: "gemini" or "claude".
    """

    document_type: DocumentType
    bill: BillRecord | None
    read_by: Literal["gemini", "claude"]


# --- F3: POST /api/v1/bills/check ---


class CheckRequest(ExtractionResult):
    """What the page sends to be checked: the bill as the user corrected it.

    A subclass, not a copy, of the AI's reply shape: one description of the
    bill for both routes, with the same extra="forbid" (an unknown field, which
    could be personal, is refused).
    """


CheckStatus = Literal["ok", "warn", "cant_check"]


class CheckPart(BaseModel):
    """One comparison inside a check, e.g. one charge row of A2.

    printed = the number on the bill, expected = what the sum gives,
    difference = printed - expected (2 decimals). Any of them is null when it
    is missing or not a number (M1 compares text).
    """

    label: str
    status: CheckStatus
    printed: float | None
    expected: float | None
    difference: float | None


class CheckResult(BaseModel):
    """One check (A1-A5, M1, M2) with its parts and one plain sentence."""

    id: Literal["A1", "A2", "A3", "A4", "A5", "M1", "M2"]
    title: str
    status: CheckStatus
    message: str
    parts: list[CheckPart]


class CheckReport(BaseModel):
    """Reply when the bill could be checked. checks are always in the order A1-A5, M1, M2."""

    status: Literal["report"]
    overall: Literal["ok", "worth_checking", "incomplete"]
    summary: str  # one sentence for the whole bill, e.g. how many checks could not run
    checks: list[CheckResult]


class CheckRefusal(BaseModel):
    """Reply for a bill we do not check (not a bill, another company, ToU, several months)."""

    status: Literal["refused"]
    reason: Literal["not_a_bill", "not_ke", "tou", "multi_month"]
    message: str


# "status" tells the two replies apart, for /docs and for a caller's code.
CheckReply = Annotated[CheckReport | CheckRefusal, Field(discriminator="status")]


class ErrorDetail(BaseModel):
    code: str  # fixed word that programs can test, e.g. "empty_file"
    message: str  # plain sentence for the person


class ErrorBody(BaseModel):
    """Every error reply looks like this: {"error": {"code", "message"}}."""

    error: ErrorDetail
