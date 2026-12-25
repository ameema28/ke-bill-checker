"""Building blocks shared by every check: compare, add up, combine (ADR-019, ADR-020).

The arithmetic checks (checks.py) and the rate checks (rates.py) both use
these, so they live in their own module: rates.py can import them without
importing checks.py, which itself runs the rate checks.

Plain Python only: no AI call, no database, no web framework.
"""
from app.models.api import CheckPart, CheckResult

OK = "ok"
WARN = "warn"
CANT_CHECK = "cant_check"

# KE rounds every line to 2 decimals and some totals to whole rupees, and we
# keep money as floats (ADR-011), so sums may differ a little without anything
# being wrong. Up to 1 is accepted (ADR-019).
MONEY_TOLERANCE_RS = 1.0
UNITS_TOLERANCE = 1.0

MISREAD_ADVICE = "A number may have been misread: please compare it with your bill first."


def close_enough(printed: float | None, expected: float | None, tolerance: float,
                 decimals: int = 2) -> str:
    """Compare a printed number with the number our sum (or the tariff) gives.

    round(..., decimals) removes float noise (100.0 - 98.99 = 1.0100000000000051),
    so a difference of exactly 1.00 is inside and 1.01 is outside. Money and
    units use 2 decimals; rates use 4 (rates.py), as printed on KE bills.
    Examples (tolerance 1.0):
        close_enough(100.0, 99.0, 1.0)  -> "ok"
        close_enough(100.0, 98.99, 1.0) -> "warn"
        close_enough(None, 99.0, 1.0)   -> "cant_check"
    """
    if printed is None or expected is None:
        return CANT_CHECK
    return OK if abs(round(printed - expected, decimals)) <= tolerance else WARN


def difference(printed: float | None, expected: float | None,
               decimals: int = 2) -> float | None:
    """printed - expected with 2 decimals (or `decimals`), or None if either is missing.

    Example: difference(8775.0, 8275.0) -> 500.0
    """
    if printed is None or expected is None:
        return None
    return round(printed - expected, decimals)


def make_part(label: str, printed: float | None, expected: float | None,
              tolerance: float, decimals: int = 2) -> CheckPart:
    """One comparison, with its status and difference filled in.

    The expected number is rounded first, and the status and the difference
    are both computed from that rounded number. Why: with the raw number a
    line could read "on the bill 514.53; our sum 514.52; difference 0.00"
    (raw sum 514.525), three numbers that do not agree with each other.
    Example: make_part("FCA", 514.53, 514.525, 1.0) -> expected 514.52 or
    514.53, and difference is always printed - expected.
    """
    shown = None if expected is None else round(expected, decimals)
    return CheckPart(
        label=label,
        status=close_enough(printed, shown, tolerance, decimals),
        printed=printed,
        expected=shown,
        difference=difference(printed, shown, decimals),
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
