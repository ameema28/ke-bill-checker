"""Rate checks R1 and R2, and expected vs charged (F4, ADR-020).

R1 compares the per-unit rate (and the units) of each variable row with the
official table; R2 compares the fixed charge per kW (and its kW) with the
table and the sanctioned load. The comparison adds up what the bill charged
and what the table gives, in rupees, plus a labelled estimate of the taxes on
the difference.

Plain Python only: no AI call, no database, no web framework, no logging.
Every rate comes from the tariff file (app/services/tariff.py); this module
holds no rate.

Three rules hold here too:
- A missing number gives "cant_check", never 0.
- "Worth checking" says the number is different from the official table we
  loaded, that it may have been misread, and to compare it with the bill
  first. We never claim that K-Electric made a mistake.
- We use the word Protected as printed on the bill. We never judge whether
  the customer qualifies.
"""
import re
from itertools import zip_longest
from typing import NamedTuple

from app.models.api import Amounts, CheckPart, CheckResult, Comparison, TariffUsed
from app.schemas import BillRecord, ChargeRow, RowKind
from app.services.compare import (
    CANT_CHECK,
    MISREAD_ADVICE,
    MONEY_TOLERANCE_RS,
    OK,
    UNITS_TOLERANCE,
    WARN,
    combine,
    make_part,
    result,
    total,
)
from app.services.tariff import (
    ExpectedLine,
    Slab,
    TariffBook,
    TariffVersion,
    choose_version,
    expected_lines,
    find_slab_index,
    parse_month,
)

# KE prints rates with up to 4 decimals (0.5194), so rates are compared with
# 4 decimals and a tolerance of half a paisa: 33.1000 and 33.105 are OK for
# 33.10, 33.1051 is not. The money tolerance of 1 would be far too loose
# here: it would accept 34.05 for 33.10.
RATE_DECIMALS = 4
RATE_TOLERANCE = 0.005
# The kW on the Fixed Charges row should equal the sanctioned load (page 21,
# Note 1); loads are printed with up to 2 decimals.
LOAD_TOLERANCE_KW = 0.01

R1_TITLE = "Per-unit rate (official tariff)"
R2_TITLE = "Fixed charge (official tariff)"

PROTECTED_NOTE = ("We use the word Protected as printed on the bill. We do not check whether"
                  " you qualify.")

# A word "protected" that is really "unprotected", "un-protected", "non-protected"
# or "non protected" must not count.
NOT_PROTECTED = re.compile(r"\b(un|non)[\s-]?protected\b")
PROTECTED = re.compile(r"\bprotected\b")
# The tariff code with only its letters and digits, in small letters. Bills print
# "Residential A1-R"; the form may hold "A1-R" or an en dash ("A1–R").
RESIDENTIAL_CODES = {"residentiala1r", "a1r"}


# --- reading the bill ---


def is_protected_label(label: str) -> bool:
    """True if a label has the word "protected", but not un-/non-protected.

    Any capitals. Not BillRecord.is_protected_label, which needs the exact
    text "(Protected)".
    Examples: "Variable Upto 100 Units (Protected)" -> True, "PROTECTED" -> True,
    "Unprotected" -> False, "Un-Protected" -> False, "Non Protected" -> False,
    "Variable Upto 300 Units" -> False
    """
    text = label.lower()
    if NOT_PROTECTED.search(text):
        return False
    return PROTECTED.search(text) is not None


def is_residential(code: str | None) -> bool:
    """True for the residential tariff code: only letters and digits count, any case.

    Spaces, hyphens, dashes and other marks are dropped first.
    Examples: "Residential A1-R", "Residential A1–R" (en dash), "A1-R",
    "RESIDENTIAL A1R", "residential a-1 r" -> True;
    "Commercial A2-C", "A2-C", "" and None -> False
    """
    if code is None:
        return False
    return re.sub(r"[^a-z0-9]", "", code.lower()) in RESIDENTIAL_CODES


def rows_of(bill: BillRecord, kind: RowKind) -> list[ChargeRow]:
    """The charge rows of one kind, in the order printed."""
    return [row for row in bill.charge_rows if row.kind == kind]


def usable_load(bill: BillRecord) -> float | None:
    """The sanctioned load if it is a real load (above 0), else None (missing)."""
    load = bill.sanctioned_load_kw
    return load if load is not None and load > 0 else None


def same_rate(a: float, b: float) -> bool:
    return abs(round(a - b, RATE_DECIMALS)) <= RATE_TOLERANCE


def looks_like_lifeline(variable_rows: list[ChargeRow], protected: bool, units: float,
                        version: TariffVersion) -> bool:
    """True if the bill looks like a lifeline bill (we do not check those).

    Either a variable label says "lifeline" / "life line", or a bill not
    labelled protected, with units within the first slab, is charged one of
    the version's lifeline rates.
    """
    labels = [row.label.lower() for row in variable_rows]
    if any("lifeline" in label or "life line" in label for label in labels):
        return True
    first_slab_end = version.unprotected[0].upto
    if protected or units > first_slab_end:
        return False
    return any(row.rate is not None and same_rate(row.rate, lifeline)
               for row in variable_rows for lifeline in version.lifeline_rates)


# --- the gates: can the rates be compared at all? ---


class RateBasis(NamedTuple):
    """What R1, R2 and the comparison need, once the bill passed every gate."""

    version: TariffVersion
    protected: bool
    units: float
    slab: Slab  # the month's slab in the bill's category
    lines: list[ExpectedLine]


def find_rate_basis(bill: BillRecord, book: TariffBook) -> tuple[RateBasis | None, str | None]:
    """(basis, None) if the rates can be compared, else (None, one plain sentence).

    The first reason found is given; R1 and R2 both show it.
    Example: a Jan-27 bill with the real file -> (None, "Rate rules for this bill
    month are not loaded.")
    """
    if bill.bill_month is None:
        return None, "The bill month is missing, so we could not choose the rate rules."
    if parse_month(bill.bill_month) is None:
        return None, ("The bill month is not a month we recognise (write it like Sep-26), so we"
                      " could not choose the rate rules.")
    version = choose_version(book, bill.bill_month)
    if version is None:
        return None, "Rate rules for this bill month are not loaded."
    if not is_residential(bill.tariff_code):
        return None, ("The tariff is missing or is not Residential A1-R. We only compare rates"
                      " for residential bills.")
    limit = version.sanctioned_load_below_kw
    if bill.sanctioned_load_kw is not None and bill.sanctioned_load_kw >= limit:
        return None, (f"The sanctioned load is {limit:g} kW or more. The official table we"
                      f" loaded gives these rates only for loads below {limit:g} kW.")
    units = total([row.units_kwh for row in bill.meter_rows])
    if units is None or units <= 0:
        return None, ("The units used are missing, 0 or below, so we could not choose the"
                      " rate slab.")
    variable_rows = rows_of(bill, RowKind.VARIABLE)
    protected = any(is_protected_label(row.label) for row in variable_rows)
    if looks_like_lifeline(variable_rows, protected, units, version):
        return None, "This looks like a lifeline bill. We do not compare lifeline rates."
    slabs = version.protected if protected else version.unprotected
    index = find_slab_index(units, slabs)
    if index is None:
        last_end = version.protected[-1].upto
        return None, (f"The bill says Protected, but the units are above {last_end}. The"
                      " official table has no protected rate for that, so we did not compare"
                      " the rates.")
    lines = expected_lines(units, slabs, previous_slab_benefit=protected)
    return RateBasis(version, protected, units, slabs[index], lines), None


def cant_check(check_id: str, title: str, sentence: str) -> CheckResult:
    return CheckResult(id=check_id, title=title, status=CANT_CHECK, message=sentence, parts=[])


# --- R1 and R2 ---


def pair_parts(numbered_rows: list[tuple[int, ChargeRow]],
               lines: list[ExpectedLine]) -> list[CheckPart]:
    """Pair (printed row number, row) with the official lines, in the order given.

    Each pair gives a rate part and a units part; a row or line without a
    partner gives one cant_check part. The printed row number names a row
    whose label is blank.
    Example: [(1, 100 units at 5), (2, 60 units at 8)] with the lines
    (100, 5), (60, 8) -> four ok parts.
    """
    parts = []
    for position, (numbered, line) in enumerate(zip_longest(numbered_rows, lines), start=1):
        if numbered is None:
            parts.append(CheckPart(label=f"Official line {position}: no matching variable row"
                                         " on the bill",
                                   status=CANT_CHECK, printed=None, expected=line.rate,
                                   difference=None))
            continue
        number, row = numbered
        label = row.label.strip() or f"Variable row {number}"
        if line is None:
            parts.append(CheckPart(label=f"{label}: no matching line in the official table",
                                   status=CANT_CHECK, printed=row.rate, expected=None,
                                   difference=None))
            continue
        parts.append(make_part(f"{label}: rate", row.rate, line.rate,
                               RATE_TOLERANCE, RATE_DECIMALS))
        parts.append(make_part(f"{label}: units", row.units, line.units, UNITS_TOLERANCE))
    return parts


def by_rate(numbered: tuple[int, ChargeRow]) -> tuple[bool, float]:
    """Sort key: lowest rate first, rows without a rate last."""
    rate = numbered[1].rate
    return rate is None, 0.0 if rate is None else rate


def check_r1(bill: BillRecord, basis: RateBasis | None, reason: str | None) -> CheckResult:
    """R1: each variable row's rate and units against the official lines.

    Rows are paired with the lines in printed order. If that gives a warning
    but the rows sorted by rate (lowest first, like the official lines) give
    all parts ok, the sorted order is used: the bill or the form may list a
    protected bill's two rows the other way round. A really wrong rate still
    warns, with the parts in printed order.
    No amounts: units x rate = amount is A2's job.
    Example: unprotected 250 units at 36.46 where the table gives 33.10 ->
    part "Variable Upto 300 Units: rate" warn, difference 3.36.
    """
    if basis is None:
        return cant_check("R1", R1_TITLE, reason)
    variable_rows = rows_of(bill, RowKind.VARIABLE)
    if not variable_rows:
        return cant_check("R1", R1_TITLE, "No variable charge row was found, so the per-unit"
                                          " rate could not be compared. " + PROTECTED_NOTE)
    numbered = list(enumerate(variable_rows, start=1))
    parts = pair_parts(numbered, basis.lines)
    if combine([part.status for part in parts]) == WARN:
        sorted_parts = pair_parts(sorted(numbered, key=by_rate), basis.lines)
        if all(part.status == OK for part in sorted_parts):
            parts = sorted_parts

    checked = result("R1", R1_TITLE, parts, {
        OK: "The per-unit rate matches the official table we loaded.",
        WARN: ("A per-unit rate, or its units, is different from the official table we loaded. "
               + MISREAD_ADVICE),
        CANT_CHECK: ("Some variable rows could not be compared with the official table because"
                     " a number or a row is missing."),
    })
    checked.message += " " + PROTECTED_NOTE
    return checked


def check_r2(bill: BillRecord, basis: RateBasis | None, reason: str | None) -> CheckResult:
    """R2: the Fixed Charges row's Rs/kW against the table, and its kW against the sanctioned load.

    Example: 2 kW at 400 per kW where the table gives 350 -> part
    "Fixed Charges: rate per kW" warn, difference 50.00.
    """
    if basis is None:
        return cant_check("R2", R2_TITLE, reason)
    fixed_rows = rows_of(bill, RowKind.FIXED)
    if not fixed_rows:
        return cant_check("R2", R2_TITLE, "No Fixed Charges row was found, so the fixed charge"
                                          " could not be compared.")
    if len(fixed_rows) > 1:
        return cant_check("R2", R2_TITLE, "The bill has more than one Fixed Charges row, so we"
                                          " could not tell which one to compare.")
    row = fixed_rows[0]
    parts = [
        make_part("Fixed Charges: rate per kW", row.rate, basis.slab.fixed_per_kw,
                  RATE_TOLERANCE, RATE_DECIMALS),
        # A missing sanctioned load makes only this part cant_check.
        make_part("Fixed Charges: kW = sanctioned load", row.units, usable_load(bill),
                  LOAD_TOLERANCE_KW),
    ]
    return result("R2", R2_TITLE, parts, {
        OK: ("The fixed charge per kW matches the official table we loaded, and its kW match the"
             " sanctioned load."),
        WARN: ("The fixed charge per kW is different from the official table we loaded, or its kW"
               " are different from the sanctioned load. " + MISREAD_ADVICE),
        CANT_CHECK: ("Part of the fixed charge could not be compared because a number is missing,"
                     " for example the sanctioned load."),
    })


# --- expected vs charged ---


def amounts(charged: float, expected: float) -> Amounts:
    """Both rounded to 2 decimals first; the difference is computed from those."""
    charged = round(charged, 2)
    expected = round(expected, 2)
    return Amounts(charged=charged, expected=expected, difference=round(charged - expected, 2))


def tax_estimate(bill: BillRecord, total_difference: float) -> float | None:
    """The taxes on the difference, estimated with the bill's own tax ratio, or None.

    Only when the difference is more than Rs 1 either way. MUCT (a fixed
    municipal charge, not a share of the bill) is taken out of the taxes
    first; no MUCT row counts as 0, a MUCT row without an amount means no
    estimate. No estimate either when Taxes and Duties or Electricity
    Charges is missing, or Electricity Charges is 0 or below.
    Example (dev-09): 840.00 x (2213.77 - 100.00) / 10839.85 -> 163.80
    """
    if abs(total_difference) <= MONEY_TOLERANCE_RS:
        return None
    charges = bill.electricity_charges
    taxes = bill.taxes_and_duties
    if taxes is None or charges is None or charges <= 0:
        return None
    muct_rows = [row for row in bill.tax_rows if row.kind == RowKind.MUCT]
    muct = total([row.amount for row in muct_rows]) if muct_rows else 0.0
    if muct is None:
        return None
    return round(total_difference * (taxes - muct) / charges, 2)


def compare_charges(bill: BillRecord, basis: RateBasis | None) -> Comparison | None:
    """Fixed, variable and total: charged on the bill vs expected from the table.

    None unless every number is there: exactly one Fixed Charges row with an
    amount, at least one variable row, an amount on every variable row, and
    a sanctioned load. A partial list is never added up.
    Also None when the variable rows' units are missing or do not add up to
    the meter units (within UNITS_TOLERANCE): a row is then probably missing
    or misread. Example: dev-03 without its second variable row would show a
    false difference of -780.60. One row of 160 units at 13.01 does add up,
    so it still shows its difference of 247.00.
    Example (dev-09): variable charged 9115.00, expected 8275.00; total
    charged 9465.00, expected 8625.00, difference 840.00, estimate 163.80.
    Never changes a check's status.
    """
    if basis is None:
        return None
    fixed_rows = rows_of(bill, RowKind.FIXED)
    variable_rows = rows_of(bill, RowKind.VARIABLE)
    load = usable_load(bill)
    if (len(fixed_rows) != 1 or fixed_rows[0].amount is None or not variable_rows
            or any(row.amount is None for row in variable_rows) or load is None):
        return None
    variable_units = total([row.units for row in variable_rows])
    if variable_units is None or abs(round(variable_units - basis.units, 2)) > UNITS_TOLERANCE:
        return None
    fixed = amounts(fixed_rows[0].amount, basis.slab.fixed_per_kw * load)
    variable = amounts(sum(row.amount for row in variable_rows),
                       sum(line.amount for line in basis.lines))
    whole = amounts(fixed.charged + variable.charged, fixed.expected + variable.expected)
    return Comparison(fixed=fixed, variable=variable, total=whole,
                      tax_estimate=tax_estimate(bill, whole.difference))


# --- all of it ---


class RateReport(NamedTuple):
    r1: CheckResult
    r2: CheckResult
    tariff: TariffUsed | None  # None when no version could be used
    comparison: Comparison | None


def check_rates(bill: BillRecord, book: TariffBook) -> RateReport:
    """R1, R2, the tariff used and the comparison, for one bill.

    Example: dev-01 with the real file -> R1 ok, R2 ok, tariff SRO-279-2026-AnnexC
    (unprotected), comparison total difference 0.00, no estimate.
    """
    basis, reason = find_rate_basis(bill, book)
    tariff = None
    if basis is not None:
        version = basis.version
        tariff = TariffUsed(id=version.id, source_title=version.source_title,
                            source_url=version.source_url, rules_as_of=version.rules_as_of,
                            category="protected" if basis.protected else "unprotected")
    return RateReport(r1=check_r1(bill, basis, reason), r2=check_r2(bill, basis, reason),
                      tariff=tariff, comparison=compare_charges(bill, basis))
