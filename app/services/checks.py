"""Arithmetic checks A1-A5, M1, M2 and the refusals (F3, ADR-019).

Plain Python only (ADR-002): no AI call, no database, no web framework. Each
check takes the corrected bill and returns a CheckResult, so every rule can be
tested with a few numbers and no server.

Three rules hold everywhere:
- A missing number (None) gives "cant_check". It is never treated as 0, and a
  real 0 is checked like any other number.
- A sum over an empty list of rows is missing too, never 0.
- "Worth checking" always says the number may have been misread and asks the
  person to compare it with the bill first. We never claim that K-Electric
  made a mistake.
"""
from app.models.api import CheckPart, CheckRefusal, CheckReport, CheckResult
from app.schemas import BillRecord, DocumentType, RowKind

OK = "ok"
WARN = "warn"
CANT_CHECK = "cant_check"

# KE rounds every line to 2 decimals and some totals to whole rupees, and we
# keep money as floats (ADR-011), so sums may differ a little without anything
# being wrong. Up to 1 is accepted (ADR-019).
MONEY_TOLERANCE_RS = 1.0
UNITS_TOLERANCE = 1.0
# People pay whole rupees, so real bills carry dues such as -0.45. Up to this
# size the amount payable is still compared with the month's total (A4 d).
SMALL_DUES_RS = 1.0

CHECK_COUNT = 7

MISREAD_ADVICE = "A number may have been misread: please compare it with your bill first."
DUES_NOT_CONFIRMED = (
    "The amount payable was not compared with the total: the bill has earlier dues, "
    "and we have not confirmed how earlier dues are added."
)

REFUSAL_MESSAGES = {
    "not_a_bill": "This does not look like an electricity bill, so there is nothing to check.",
    "not_ke": "This looks like another company's bill. This tool only checks K-Electric "
              "residential bills.",
    "tou": "Time-of-use bills aren't supported yet.",
    "multi_month": "Multi-month bills aren't supported yet.",
}


# --- building blocks ---


def close_enough(printed: float | None, expected: float | None, tolerance: float) -> str:
    """Compare a printed number with the number our sum gives.

    round(..., 2) removes float noise (100.0 - 98.99 = 1.0100000000000051),
    so a difference of exactly 1.00 is inside and 1.01 is outside.
    Examples (tolerance 1.0):
        close_enough(100.0, 99.0, 1.0)  -> "ok"
        close_enough(100.0, 98.99, 1.0) -> "warn"
        close_enough(None, 99.0, 1.0)   -> "cant_check"
    """
    if printed is None or expected is None:
        return CANT_CHECK
    return OK if abs(round(printed - expected, 2)) <= tolerance else WARN


def difference(printed: float | None, expected: float | None) -> float | None:
    """printed - expected with 2 decimals, or None if either is missing.

    Example: difference(8775.0, 8275.0) -> 500.0
    """
    if printed is None or expected is None:
        return None
    return round(printed - expected, 2)


def make_part(label: str, printed: float | None, expected: float | None,
              tolerance: float) -> CheckPart:
    """One comparison, with its status and difference filled in.

    The expected number is rounded first, and the status and the difference
    are both computed from that rounded number. Why: with the raw number a
    line could read "on the bill 514.53; our sum 514.52; difference 0.00"
    (raw sum 514.525), three numbers that do not agree with each other.
    Example: make_part("FCA", 514.53, 514.525, 1.0) -> expected 514.52 or
    514.53, and difference is always printed - expected.
    """
    shown = None if expected is None else round(expected, 2)
    return CheckPart(
        label=label,
        status=close_enough(printed, shown, tolerance),
        printed=printed,
        expected=shown,
        difference=difference(printed, shown),
    )


def total(values: list[float | None]) -> float | None:
    """Add up numbers; None if any is missing or if there is nothing to add.

    An empty list gives None, not 0: if no charge rows were found, comparing
    Electricity Charges with 0 would raise a false alarm.
    Examples:
        total([350.0, 8275.0]) -> 8625.0
        total([350.0, None])   -> None
        total([])              -> None
    """
    if not values or any(value is None for value in values):
        return None
    return round(sum(values), 2)


def times(a: float | None, b: float | None) -> float | None:
    """a x b, or None if either is missing."""
    if a is None or b is None:
        return None
    return a * b


def plus(a: float | None, b: float | None) -> float | None:
    """a + b, or None if either is missing."""
    if a is None or b is None:
        return None
    return a + b


def is_small_due(value: float | None) -> bool:
    """True if a due is known and within +/- SMALL_DUES_RS.

    Examples: is_small_due(-0.45) -> True, is_small_due(1.0) -> True,
    is_small_due(1.01) -> False, is_small_due(None) -> False
    """
    return value is not None and abs(round(value, 2)) <= SMALL_DUES_RS


def combine(statuses: list[str]) -> str:
    """One status for a check from the status of its parts.

    Any warn -> warn; else any cant_check -> cant_check; else ok.
    No parts at all -> cant_check (nothing was compared).
    Examples:
        combine(["ok", "warn", "cant_check"]) -> "warn"
        combine(["ok", "cant_check"])         -> "cant_check"
        combine([])                           -> "cant_check"
    """
    if not statuses:
        return CANT_CHECK
    if WARN in statuses:
        return WARN
    if CANT_CHECK in statuses:
        return CANT_CHECK
    return OK


def result(check_id: str, title: str, parts: list[CheckPart], sentences: dict[str, str]) -> CheckResult:
    """Wrap parts into a CheckResult; the sentence is chosen by the combined status."""
    status = combine([part.status for part in parts])
    return CheckResult(id=check_id, title=title, status=status,
                       message=sentences[status], parts=parts)


# --- the checks ---


def check_a1(bill: BillRecord) -> CheckResult:
    """A1: on each meter row, units = current reading - previous reading.

    Example: previous 42641, current 42891, units 250 -> part "ok".
    A current reading below the previous one is always "warn".
    """
    parts = []
    reading_went_down = False
    for number, row in enumerate(bill.meter_rows, start=1):
        used = None
        if row.current_reading is not None and row.previous_reading is not None:
            used = row.current_reading - row.previous_reading
        part = make_part(f"Meter row {number} ({row.register_name.value}): units",
                         row.units_kwh, used, UNITS_TOLERANCE)
        if used is not None and used < 0:
            # Units cannot be negative, whatever the printed units say.
            reading_went_down = True
            part.status = WARN
        parts.append(part)

    warn = "The units used do not match the change in the meter readings. " + MISREAD_ADVICE
    if reading_went_down:
        warn += (" The current reading is below the previous one: the meter may have been"
                 " replaced, or a reading misread.")
    return result("A1", "Meter readings and units used", parts, {
        OK: "The units used match the change in the meter readings.",
        WARN: warn,
        CANT_CHECK: ("We could not compare the units with the meter readings because a number"
                     " or a meter row is missing."),
    })


def charge_row_labels(bill: BillRecord) -> list[str]:
    """The label of each charge row, with "(row n)" added where it would be unclear.

    A normal bill has two "Uniform Quarterly Adjustment" rows, so the person
    must be told which one is meant. A blank label gets a number too.
    Example: [..., "Uniform Quarterly Adjustment (row 3)",
              "Uniform Quarterly Adjustment (row 4)", "FCA Jul-26", ...]
    """
    labels = [row.label.strip() for row in bill.charge_rows]
    named = []
    for number, label in enumerate(labels, start=1):
        if not label:
            named.append(f"Charge row (row {number})")
        elif labels.count(label) > 1:
            named.append(f"{label} (row {number})")
        else:
            named.append(label)
    return named


def check_a2(bill: BillRecord) -> CheckResult:
    """A2: on each charge row (not tax rows), units x rate = amount.

    Example: 250 units x 33.10 = 8275.00, printed 8775.00 -> part "warn",
    difference 500.0.
    """
    parts = [
        make_part(label, row.amount, times(row.units, row.rate), MONEY_TOLERANCE_RS)
        for label, row in zip(charge_row_labels(bill), bill.charge_rows)
    ]
    return result("A2", "Units × rate = amount", parts, {
        OK: "Each charge row's amount matches its units times its rate.",
        WARN: "At least one charge row's amount does not match its units times its rate. "
              + MISREAD_ADVICE,
        CANT_CHECK: ("Some charge rows could not be checked because the units, rate or amount"
                     " is missing, or no charge row was found."),
    })


def check_a3(bill: BillRecord) -> CheckResult:
    """A3: the units on the Uniform Quarterly Adjustment rows add up to the units used.

    Example: UQA units 105 + 145 = 250 = meter units 250 -> "ok".
    """
    uqa_units = [row.units for row in bill.charge_rows if row.kind == RowKind.UQA]
    if not uqa_units:
        return CheckResult(
            id="A3", title="Adjustment units = units used", status=CANT_CHECK,
            message="No Uniform Quarterly Adjustment row was found, so this could not be checked.",
            parts=[],
        )
    meter_units = total([row.units_kwh for row in bill.meter_rows])
    part = make_part("Uniform Quarterly Adjustment units = units used",
                     total(uqa_units), meter_units, UNITS_TOLERANCE)
    return result("A3", "Adjustment units = units used", [part], {
        OK: "The Uniform Quarterly Adjustment units add up to the units used.",
        WARN: "The Uniform Quarterly Adjustment units do not add up to the units used. "
              + MISREAD_ADVICE,
        CANT_CHECK: ("We could not compare these units because a number or a meter row is"
                     " missing."),
    })


def check_a4(bill: BillRecord) -> CheckResult:
    """A4: the rows add up to the subtotals, the subtotals to the total, the total to the payable.

    Part (d) runs only when both earlier dues are within +/- Rs 1 (ADR-019):
    the payable is then the month's total rounded to a whole rupee. With larger
    or missing dues we do not guess how they are added, so (d) is cant_check.
    """
    charges = bill.electricity_charges
    taxes = bill.taxes_and_duties
    month_total = bill.current_month_total
    parts = [
        make_part("Charge rows add up to Electricity Charges", charges,
                  total([row.amount for row in bill.charge_rows]), MONEY_TOLERANCE_RS),
        make_part("Tax rows add up to Taxes and Duties", taxes,
                  total([row.amount for row in bill.tax_rows]), MONEY_TOLERANCE_RS),
        make_part("Electricity Charges + Taxes and Duties = Electricity Charges for current month",
                  month_total, plus(charges, taxes), MONEY_TOLERANCE_RS),
    ]
    payable_label = "Amount Payable within Due Date = Electricity Charges for current month"
    dues_are_small = is_small_due(bill.previous_dues) and is_small_due(bill.remaining_dues)
    if dues_are_small:
        parts.append(make_part(payable_label, bill.amount_payable_within_due_date,
                               month_total, MONEY_TOLERANCE_RS))
    else:
        parts.append(CheckPart(label=payable_label, status=CANT_CHECK,
                               printed=bill.amount_payable_within_due_date,
                               expected=None, difference=None))

    status = combine([part.status for part in parts])
    sentences = []
    if status == OK:
        sentences.append("The rows add up to the subtotals, and the subtotals to the amount payable.")
    elif status == WARN:
        sentences.append("At least one total does not match the rows above it. " + MISREAD_ADVICE)
    elif any(part.status == CANT_CHECK for part in parts[:3]) or (
        dues_are_small and parts[3].status == CANT_CHECK
    ):
        sentences.append("Some totals could not be checked because a number or a row is missing.")
    if not dues_are_small:
        sentences.append(DUES_NOT_CONFIRMED)
    return CheckResult(id="A4", title="Rows add up to the totals", status=status,
                       message=" ".join(sentences), parts=parts)


def check_a5(bill: BillRecord) -> CheckResult:
    """A5: late payment surcharge = 5% / 10% of Electricity Charges (before taxes),
    and the amount payable with each = payable within due date + that surcharge.

    Example: Electricity Charges 9975.09 -> 5% = 498.75, 10% = 997.51.
    """
    charges = bill.electricity_charges
    payable = bill.amount_payable_within_due_date
    parts = []
    for percent, printed_lps in ((5, bill.lps_5_amount), (10, bill.lps_10_amount)):
        parts.append(make_part(f"Late Payment Surcharge ({percent}%)", printed_lps,
                               times(charges, percent / 100), MONEY_TOLERANCE_RS))
    for percent, printed_lps, printed_with in (
        (5, bill.lps_5_amount, bill.amount_payable_with_5_lps),
        (10, bill.lps_10_amount, bill.amount_payable_with_10_lps),
    ):
        parts.append(make_part(f"Amount Payable with {percent}% LPS", printed_with,
                               plus(payable, printed_lps), MONEY_TOLERANCE_RS))
    return result("A5", "Late payment surcharge", parts, {
        OK: ("The late payment surcharges are 5% and 10% of Electricity Charges, and the"
             " amounts payable after the due date add up."),
        WARN: ("A late payment surcharge or an amount payable after the due date does not add"
               " up. " + MISREAD_ADVICE),
        CANT_CHECK: "Some surcharge sums could not be checked because a number is missing.",
    })


def check_m1(bill: BillRecord) -> CheckResult:
    """M1: Bill Charge Mode is NORM (a normal meter reading).

    Examples: "NORM" or " norm " -> ok; "AVG" -> warn; None, "" or "   " -> cant_check.
    """
    mode = bill.bill_charge_mode
    if mode is None or not mode.strip():
        # A blank box means the value is missing, not that it is something else.
        status = CANT_CHECK
    elif mode.strip().upper() == "NORM":
        status = OK
    else:
        status = WARN
    part = CheckPart(label="Bill Charge Mode is NORM", status=status,
                     printed=None, expected=None, difference=None)
    return result("M1", "Normal meter reading", [part], {
        OK: "The bill is marked as a normal reading (NORM).",
        WARN: ("The bill is not marked as a normal reading, so the units may be an estimate."
               " The Bill Charge Mode may have been misread: please compare it with your bill"
               " first."),
        CANT_CHECK: "The Bill Charge Mode is missing, so this could not be checked.",
    })


def check_m2(bill: BillRecord) -> CheckResult:
    """M2: the bill covers one month. (More than one was already refused.)

    Examples: 1 -> ok; 0 -> warn; None -> cant_check.
    """
    months = bill.no_of_months
    if months is None:
        status = CANT_CHECK
    elif months == 1:
        status = OK
    else:
        status = WARN
    part = CheckPart(label="No. of Month(s) = 1", status=status,
                     printed=months, expected=1, difference=difference(months, 1))
    return result("M2", "One month billed", [part], {
        OK: "The bill covers one month.",
        WARN: "The number of months is below 1. " + MISREAD_ADVICE,
        CANT_CHECK: "The number of months is missing, so this could not be checked.",
    })


CHECKS = (check_a1, check_a2, check_a3, check_a4, check_a5, check_m1, check_m2)


# --- refusals and the whole report ---


def find_refusal(document_type: DocumentType, bill: BillRecord | None) -> CheckRefusal | None:
    """The reason we do not check this document, or None if we can check it.

    Order: not a bill, another company's bill, time-of-use, several months.
    Example: a KE bill with "Energy - Off Peak" and "Energy - Peak" rows -> "tou".
    """
    reason = None
    if document_type == DocumentType.NOT_A_BILL:
        reason = "not_a_bill"
    elif document_type == DocumentType.OTHER_BILL:
        reason = "not_ke"
    elif bill is not None and bill.is_tou:
        reason = "tou"
    elif bill is not None and bill.no_of_months is not None and bill.no_of_months > 1:
        reason = "multi_month"
    if reason is None:
        return None
    return CheckRefusal(status="refused", reason=reason, message=REFUSAL_MESSAGES[reason])


def run_checks(bill: BillRecord) -> CheckReport:
    """Run every check in order and give the overall result.

    Overall: any warn -> worth_checking; else any cant_check -> incomplete;
    else ok. A bill is never called ok if a check could not run.
    Example: dev-01 (a clean bill) -> overall "ok", 7 checks "ok".
    """
    checks = [check(bill) for check in CHECKS]
    warned = sum(check.status == WARN for check in checks)
    not_run = sum(check.status == CANT_CHECK for check in checks)

    if warned:
        overall = "worth_checking"
        verb = "is" if warned == 1 else "are"
        summary = f"{warned} of {CHECK_COUNT} checks {verb} worth checking. {MISREAD_ADVICE}"
        if not_run:
            summary += f" {not_run} could not run."
    elif not_run:
        overall = "incomplete"
        summary = (f"{not_run} of {CHECK_COUNT} checks could not run, so we cannot say that the"
                   " whole bill adds up.")
    else:
        overall = "ok"
        summary = (f"All {CHECK_COUNT} checks agree. Rates are not compared with the official"
                   " tariff yet.")
    return CheckReport(status="report", overall=overall, summary=summary, checks=checks)
