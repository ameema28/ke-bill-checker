"""Request and response models of the API.

FastAPI checks our own replies against these and lists them at /docs, so the
shape a caller receives cannot drift by accident.
"""
import math
from datetime import date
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


# No number on a household bill comes near this. Anything bigger is a typo or
# an attempt to break the sums, so it is refused at the request border.
LARGEST_NUMBER = 1_000_000_000


def is_unsafe_number(value) -> bool:
    """True for NaN, infinity, or a number beyond +/- LARGEST_NUMBER.

    Why: Pydantic accepts "NaN" and "Infinity" for a float, and every
    comparison with NaN is False, so a check like abs(a - b) > 1 would
    answer "ok" for NaN.
    Examples: is_unsafe_number(float("nan")) -> True, is_unsafe_number(1e300) -> True,
    is_unsafe_number(12020.24) -> False, is_unsafe_number("NORM") -> False
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, int):
        # Checked apart: math.isfinite(10**400) would raise OverflowError.
        return abs(value) > LARGEST_NUMBER
    return not math.isfinite(value) or abs(value) > LARGEST_NUMBER


def find_unsafe_number(model: BaseModel, location: tuple = ()) -> tuple | None:
    """The location of the first unsafe number in a parsed request, or None.

    The location has the same form as in Pydantic's errors, so the same plain
    words describe it. It is done here rather than in app/schemas.py, so the
    schema sent to the AI does not change (ADR-019).
    Example: a NaN rate on the second charge row -> ("bill", "charge_rows", 1, "rate")
    """
    for name in type(model).model_fields:
        value = getattr(model, name)
        items = list(enumerate(value)) if isinstance(value, list) else [(None, value)]
        for index, item in items:
            here = location + ((name,) if index is None else (name, index))
            if isinstance(item, BaseModel):
                found = find_unsafe_number(item, here)
                if found is not None:
                    return found
            elif is_unsafe_number(item):
                return here
    return None


# Plain words for each field, used to name a field in a 422 reply without
# repeating what was sent, e.g. ("bill", "charge_rows", 1, "rate") ->
# "Charges, row 2: rate". Words follow the labels printed on the bill.
FIELD_WORDS = {
    "document_type": "Document type",
    "bill": "Bill",
    "bill_month": "Bill month",
    "issue_date": "Issue date",
    "due_date": "Due date",
    "sanctioned_load_kw": "Sanctioned load (kW)",
    "connected_load_kw": "Connected load (kW)",
    "tariff_code": "Tariff",
    "customer_type": "Customer type",
    "meter_rows": "Meter",
    "usage_history": "Usage history",
    "reading_date": "Reading date",
    "no_of_months": "No. of Month(s)",
    "bill_charge_mode": "Bill Charge Mode",
    "installation_date": "Installation date",
    "charge_rows": "Charges",
    "electricity_charges": "Electricity Charges",
    "tax_rows": "Taxes",
    "taxes_and_duties": "Taxes and Duties",
    "current_month_total": "Electricity Charges for current month",
    "opening_balance": "Opening Balance",
    "payments_adjustment": "Payments/Adjustment",
    "previous_dues": "Previous Dues",
    "remaining_dues": "Remaining Dues",
    "current_bill_amount": "Current Bill Amount",
    "amount_payable_within_due_date": "Amount Payable within Due Date",
    "lps_5_amount": "Late Payment Surcharge (5%)",
    "lps_10_amount": "Late Payment Surcharge (10%)",
    "amount_payable_with_5_lps": "Amount Payable with 5% LPS",
    "amount_payable_with_10_lps": "Amount Payable with 10% LPS",
    "previous_reading_date": "Previous reading date",
    # fields inside a row
    "register_name": "register",
    "previous_reading": "previous reading",
    "current_reading": "current reading",
    "units_kwh": "units",
    "mdi_kw": "MDI (kW)",
    "month": "month",
    "kind": "type",
    "label": "label",
    "units": "units",
    "rate": "rate",
    "amount": "amount",
}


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
    """One check (A1-A5, R1, R2, M1, M2) with its parts and one plain sentence."""

    id: Literal["A1", "A2", "A3", "A4", "A5", "R1", "R2", "M1", "M2"]
    title: str
    status: CheckStatus
    message: str
    parts: list[CheckPart]


class TariffUsed(BaseModel):
    """The official tariff version that R1 and R2 used (F4), so a person can check it."""

    id: str  # e.g. "SRO-279-2026-AnnexC"
    source_title: str
    source_url: str  # always https (checked when the tariff file is loaded)
    rules_as_of: date
    category: Literal["protected", "unprotected"]  # from the bill's own label


class Amounts(BaseModel):
    """Rupees: charged = on the bill, expected = from the official table,
    difference = charged - expected, computed from the two rounded numbers."""

    charged: float
    expected: float
    difference: float


class Comparison(BaseModel):
    """Expected vs charged for the fixed and variable charges (F4).

    tax_estimate is an ESTIMATE of the taxes on the total difference, using
    the bill's own tax ratio; null when the difference is Rs 1 or less, or a
    number it needs is missing. It never changes a check's status.
    """

    fixed: Amounts
    variable: Amounts
    total: Amounts
    tax_estimate: float | None


class CheckReport(BaseModel):
    """Reply when the bill could be checked. checks are always in the order A1-A5, R1, R2, M1, M2.

    tariff is null when no tariff version could be used for this bill;
    comparison is null then too, or when a number it needs is missing.
    """

    status: Literal["report"]
    overall: Literal["ok", "worth_checking", "incomplete"]
    summary: str  # one sentence for the whole bill, e.g. how many checks could not run
    checks: list[CheckResult]
    tariff: TariffUsed | None
    comparison: Comparison | None


class CheckRefusal(BaseModel):
    """Reply for a bill we do not check (not a bill, another company, ToU, several months)."""

    status: Literal["refused"]
    reason: Literal["not_a_bill", "not_ke", "tou", "multi_month"]
    message: str


# "status" tells the two replies apart, for /docs and for a caller's code.
CheckReply = Annotated[CheckReport | CheckRefusal, Field(discriminator="status")]


# --- F5: POST /api/v1/bills/complaint ---


class ComplaintDraft(BaseModel):
    """A ready message to K-Electric about the flagged checks (F5, ADR-023).

    points = how many things the message asks about. may_go_up is true when
    the official rates give more than Rs 1 MORE than the bill, so a corrected
    bill could be higher; the page then warns the person.
    """

    status: Literal["draft"]
    subject: str
    body: str
    points: int
    may_go_up: bool


class NothingFlagged(BaseModel):
    """Reply when no check is "Worth checking": there is nothing to ask about."""

    status: Literal["nothing_flagged"]
    message: str


ComplaintReply = Annotated[ComplaintDraft | NothingFlagged | CheckRefusal,
                           Field(discriminator="status")]


class ErrorDetail(BaseModel):
    code: str  # fixed word that programs can test, e.g. "empty_file"
    message: str  # plain sentence for the person


class ErrorBody(BaseModel):
    """Every error reply looks like this: {"error": {"code", "message"}}."""

    error: ErrorDetail
