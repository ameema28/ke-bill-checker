"""Response models of the API.

FastAPI checks our own replies against these and lists them at /docs, so the
shape a caller receives cannot drift by accident.
"""
from typing import Literal

from pydantic import BaseModel

from app.schemas import BillRecord, DocumentType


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


class ErrorDetail(BaseModel):
    code: str  # fixed word that programs can test, e.g. "empty_file"
    message: str  # plain sentence for the person


class ErrorBody(BaseModel):
    """Every error reply looks like this: {"error": {"code", "message"}}."""

    error: ErrorDetail
