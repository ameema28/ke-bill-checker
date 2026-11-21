"""BillRecord schema for KE Bill Checker.

Source of truth: claude/BILL_LAYOUT.md. Only non-personal fields exist here.
extra="forbid" means any unknown field (e.g. a name or account number) is rejected,
so personal data cannot sneak into a record by accident.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    # Why: reject unknown keys, so personal fields can never be stored by mistake.
    model_config = ConfigDict(extra="forbid")


class RegisterName(str, Enum):
    ENERGY = "Energy"
    OFF_PEAK = "Energy - Off Peak"
    PEAK = "Energy - Peak"


class MeterRow(Strict):
    """One row of 'Electricity You Have Used'."""
    register_name: RegisterName
    previous_reading: Optional[float] = None
    current_reading: Optional[float] = None
    units_kwh: Optional[float] = None
    mdi_kw: Optional[float] = None


class UsageMonth(Strict):
    """One bar of the 13 Month Usage History chart."""
    month: str = Field(pattern=r"^[A-Z][a-z]{2}-\d{2}$")  # e.g. "Sep-26"
    units: Optional[float] = None


class RowKind(str, Enum):
    FIXED = "fixed"
    VARIABLE = "variable"
    UQA = "uqa"
    FCA = "fca"
    PHL = "phl"
    ELECTRICITY_DUTY = "electricity_duty"
    SALES_TAX = "sales_tax"
    MUCT = "muct"
    OTHER = "other"


class ChargeRow(Strict):
    """One line of 'Bill Calculation'. units/rate may be blank on the bill."""
    kind: RowKind
    label: str  # exact text, e.g. "Variable Upto 100 Units (Protected)"
    units: Optional[float] = None
    rate: Optional[float] = None
    amount: Optional[float] = None


class BillRecord(Strict):
    # --- header (non-personal only) ---
    bill_month: Optional[str] = Field(None, pattern=r"^[A-Z][a-z]{2}-\d{2}$")
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    sanctioned_load_kw: Optional[float] = None
    connected_load_kw: Optional[float] = None
    tariff_code: Optional[str] = None  # e.g. "Residential A1-R"
    customer_type: Optional[str] = None  # REGULAR / STAR

    # --- usage ---
    meter_rows: list[MeterRow] = []
    usage_history: list[UsageMonth] = []  # oldest -> current

    # --- bill calculation header ---
    reading_date: Optional[date] = None
    no_of_months: Optional[int] = None
    bill_charge_mode: Optional[str] = None  # "NORM" seen on normal bills
    installation_date: Optional[date] = None

    # --- bill calculation rows and totals ---
    charge_rows: list[ChargeRow] = []  # fixed, variable, UQA, FCA, PHL
    electricity_charges: Optional[float] = None
    tax_rows: list[ChargeRow] = []  # ED, sales tax, MUCT
    taxes_and_duties: Optional[float] = None
    current_month_total: Optional[float] = None  # "Electricity Charges for current month"

    # --- balances and payable ---
    opening_balance: Optional[float] = None
    payments_adjustment: Optional[float] = None
    previous_dues: Optional[float] = None
    remaining_dues: Optional[float] = None
    current_bill_amount: Optional[float] = None
    amount_payable_within_due_date: Optional[float] = None
    lps_5_amount: Optional[float] = None
    lps_10_amount: Optional[float] = None
    amount_payable_with_5_lps: Optional[float] = None
    amount_payable_with_10_lps: Optional[float] = None

    # --- typed by the user, never extracted ---
    previous_reading_date: Optional[date] = None

    # --- helpers used by checks ---
    @property
    def is_tou(self) -> bool:
        return any(r.register_name != RegisterName.ENERGY for r in self.meter_rows)

    @property
    def is_protected_label(self) -> bool:
        return any("(Protected)" in r.label for r in self.charge_rows if r.kind == RowKind.VARIABLE)

    def rows(self, kind: RowKind) -> list[ChargeRow]:
        return [r for r in self.charge_rows + self.tax_rows if r.kind == kind]


class DocumentType(str, Enum):
    KE_BILL = "ke_bill"
    OTHER_BILL = "other_bill"  # another company's bill
    NOT_A_BILL = "not_a_bill"


class ExtractionResult(Strict):
    """What the LLM returns. bill is None unless document_type == ke_bill."""
    document_type: DocumentType
    bill: Optional[BillRecord] = None
