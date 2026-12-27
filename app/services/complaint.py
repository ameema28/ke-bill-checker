"""The message to K-Electric: a fixed template filled from the flagged checks (F5, ADR-023).

Plain Python only: no AI call, no database, no logging. write_draft takes the
bill and its own check report and returns the text. The route runs the checks
itself, so nobody can send us a made-up finding.

Four rules hold everywhere:
- Only a part with status "warn" becomes a point. What we could not check is
  never mentioned: we have nothing to say about it.
- Every number comes from the bill, the report, the tariff's title or the 5% /
  10% rule. A missing number is left out in plain words, never guessed.
- The message asks, it does not accuse. A number may simply have been misread.
- Our tax estimate is never in it: it is not a number from the bill.

All numbers in the examples below are invented.
"""
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

from app.models.api import CheckPart, CheckReport, ComplaintDraft, NothingFlagged
from app.schemas import BillRecord, ChargeRow, RowKind
from app.services.compare import MONEY_TOLERANCE_RS, WARN
from app.services.tariff import parse_month

NOTHING_FLAGGED = "Our checks flagged nothing on this bill, so there is nothing to ask about."

# Written out here, not taken from Python's calendar module: that one follows
# the language of the computer it runs on.
FULL_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")

# A label is free text from the bill. This is longer than any label on a KE
# bill, and short enough that a strange one cannot take over the message.
LONGEST_LABEL = 60

NO_MONTH = "[bill month]"
SIGNATURE = ("Thank you,\n[your name]\nAccount number: [your account number]\n"
             "Phone: [your phone number]")


class NumberMissing(Exception):
    """A sentence needs a number (or a row) that is not there.

    Caught in point_text, which then uses the sentence without numbers.
    """


# --- numbers and labels as text ---


def rounded(value: float | None, decimals: int) -> Decimal:
    """The number with this many decimals, a half rounded up, never "-0".

    Decimal and not Python's own rounding, so a number looks the same here
    and on the page: 0.125 -> 0.13 (Python's format would give 0.12).
    """
    if value is None:
        raise NumberMissing
    number = Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return abs(number) if number == 0 else number


def money(value: float | None) -> str:
    """8113 -> "Rs 8,113.00", -47.25 -> "Rs -47.25", -0.001 -> "Rs 0.00"."""
    return f"Rs {rounded(value, 2):,f}"


def rate(value: float | None) -> str:
    """2 to 4 decimals, as on the bill: 20.5 -> "Rs 20.50", 0.1234 -> "Rs 0.1234"."""
    whole, decimals = f"{rounded(value, 4):,f}".split(".")
    return f"Rs {whole}.{decimals.rstrip('0').ljust(2, '0')}"


def plain(value: float | None) -> str:
    """Units, kW and readings, no zeros at the end: 17557.0 -> "17,557", 104.50 -> "104.5"."""
    text = f"{rounded(value, 2):,f}"
    return text.rstrip("0").rstrip(".")


def units(value: float | None) -> str:
    """1 -> "1 unit", 2 -> "2 units", 0 -> "0 units"."""
    text = plain(value)
    return f"{text} unit" if text == "1" else f"{text} units"


def kilowatts(value: float | None) -> str:
    """2.0 -> "2 kW"."""
    return f"{plain(value)} kW"


def more_or_less(part: CheckPart) -> str:
    """How far the bill is from the sum: printed 550, sum 500 -> "That is Rs 50.00 more."

    The sign is that of printed minus expected, so "less" means that the bill
    shows less than the sum gives.
    """
    if part.difference is None:
        raise NumberMissing
    return f"That is {money(abs(part.difference))} {'more' if part.difference > 0 else 'less'}."


def clean_label(label: str) -> str:
    """A label as one short line: "Fixed \\n  Charges" -> "Fixed Charges".

    Line breaks, tabs and invisible characters become single spaces, then the
    text is cut after LONGEST_LABEL characters.
    """
    visible = "".join(sign if sign.isprintable() else " " for sign in label)
    return " ".join(visible.split())[:LONGEST_LABEL].rstrip()


def month_text(printed: str | None) -> str:
    """"Oct-26" -> "October 2026", None -> "[bill month]", "Abc-26" -> "Abc-26"."""
    if not printed:
        return NO_MONTH
    month = parse_month(printed)
    if month is None:
        return printed
    return f"{FULL_MONTHS[month[1] - 1]} {month[0]}"


# --- which row a part is about ---


def charge_row(bill: BillRecord, position: int) -> ChargeRow:
    """The charge row at this position (0 = first)."""
    if position >= len(bill.charge_rows):
        raise NumberMissing
    return bill.charge_rows[position]


def on_the_line(bill: BillRecord, position: int) -> str:
    """How the message names a charge row (position 0 = first).

    'On the line "Fixed Charges"'; without a label 'On charge row 5'. A normal
    bill has two "Uniform Quarterly Adjustment" lines, so a label that occurs
    twice also gets its row number: '... Adjustment" (charge row 4)'.
    """
    labels = [clean_label(row.label) for row in bill.charge_rows]
    label = labels[position]
    if not label:
        return f"On charge row {position + 1}"
    row_number = f" (charge row {position + 1})" if labels.count(label) > 1 else ""
    return f'On the line "{label}"{row_number}'


# --- one sentence function per check: (bill, part number, part) -> sentence ---
# The part number counts from 0, in the order checks.py and rates.py make them.


def a1_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """One part per meter row. A reading that went down gets its own question."""
    if number >= len(bill.meter_rows):
        raise NumberMissing
    row = bill.meter_rows[number]
    before, now = plain(row.previous_reading), plain(row.current_reading)
    where = f"On meter row {number + 1}, " if len(bill.meter_rows) > 1 else ""
    if row.current_reading < row.previous_reading:
        text = (f"the current meter reading ({now}) is lower than the previous one ({before})."
                " Was the meter replaced, or is one of the readings wrong?")
    else:
        text = (f"the meter went from {before} to {now}, which is {units(part.expected)},"
                f" but the bill shows {units(part.printed)}.")
    return where + text if where else text[0].upper() + text[1:]


def a2_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """One part per charge row. A Fixed Charges row counts kW, not units."""
    row = charge_row(bill, number)
    count = kilowatts(row.units) if row.kind == RowKind.FIXED else units(row.units)
    return (f"{on_the_line(bill, number)}, {count} at {rate(row.rate)} comes to"
            f" {money(part.expected)}, but the bill shows {money(part.printed)}."
            f" {more_or_less(part)}")


def a3_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """Printed = the adjustment lines added up, expected = the units used."""
    return (f'The units on the "Uniform Quarterly Adjustment" lines add up to'
            f" {plain(part.printed)}, but the bill shows {units(part.expected)} used.")


# The four parts of A4: rows and charges, rows and taxes, the month, the payable.
A4_SENTENCES = (
    'The charges listed on the bill add up to {expected}, but "Electricity Charges" shows'
    " {printed}.",
    'The taxes listed on the bill add up to {expected}, but "Taxes and Duties" shows {printed}.',
    '"Electricity Charges" and "Taxes and Duties" together come to {expected}, but the total'
    " for the month shows {printed}.",
    "The total for the month is {expected}, but the amount payable within the due date is"
    " {printed}.",
)
# The four parts of A5: the 5% and the 10% surcharge, then the payable with each.
A5_SENTENCES = (
    '5% of "Electricity Charges" is {expected}, but the 5% late payment surcharge shows'
    " {printed}.",
    '10% of "Electricity Charges" is {expected}, but the 10% late payment surcharge shows'
    " {printed}.",
    "The amount payable within the due date plus the 5% late payment surcharge comes to"
    " {expected}, but the bill shows {printed}.",
    "The amount payable within the due date plus the 10% late payment surcharge comes to"
    " {expected}, but the bill shows {printed}.",
)


def sum_sentence(sentences: tuple[str, ...], number: int, part: CheckPart) -> str:
    """The sentence for this part, with its two amounts and the difference."""
    if number >= len(sentences):
        raise NumberMissing
    text = sentences[number].format(expected=money(part.expected), printed=money(part.printed))
    return f"{text} {more_or_less(part)}"


def a4_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    return sum_sentence(A4_SENTENCES, number, part)


def a5_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    return sum_sentence(A5_SENTENCES, number, part)


def r1_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """Two parts per variable row: first its rate, then its units.

    When R1 warns, rates.py keeps the rows in printed order, so parts 0 and 1
    belong to the first variable row, 2 and 3 to the second, and so on.
    """
    variable_rows = [position for position, row in enumerate(bill.charge_rows)
                     if row.kind == RowKind.VARIABLE]
    if number // 2 >= len(variable_rows):
        raise NumberMissing
    line = on_the_line(bill, variable_rows[number // 2])
    if number % 2 == 0:
        return (f"{line}, the bill charges {rate(part.printed)} per unit."
                f" The official rate is {rate(part.expected)}.")
    return (f"{line}, the bill charges {units(part.printed)}."
            f" By the official tariff it is {units(part.expected)}.")


def r2_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """Two parts: the rate per kW, then the kW against the sanctioned load."""
    if number == 0:
        return (f"The bill charges a fixed charge of {rate(part.printed)} per kW."
                f" The official rate is {rate(part.expected)}.")
    return (f"The fixed charge is for {kilowatts(part.printed)}, but the sanctioned load on the"
            f" bill is {kilowatts(part.expected)}.")


M1_SENTENCE = ('The bill charge mode is not "NORM". Were my units read from the meter, or are'
               " they an estimate?")


def m1_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    """Always the same words: the printed mode is free text and is not repeated."""
    return M1_SENTENCE


def m2_sentence(bill: BillRecord, number: int, part: CheckPart) -> str:
    return (f"The bill shows {plain(part.printed)} as the number of months. Please tell me which"
            " period I was billed for.")


# Every check id has one sentence function; a test compares this with the
# checks of a real report, so a new check cannot be forgotten.
SENTENCES: dict[str, Callable[[BillRecord, int, CheckPart], str]] = {
    "A1": a1_sentence, "A2": a2_sentence, "A3": a3_sentence, "A4": a4_sentence,
    "A5": a5_sentence, "R1": r1_sentence, "R2": r2_sentence, "M1": m1_sentence,
    "M2": m2_sentence,
}

# Used when a number is missing. A flagged part always has its numbers today;
# this makes sure that a later change can never put "None" into a message.
WITHOUT_NUMBERS = {
    "A1": "The units used do not match the change in the meter readings.",
    "A2": "On one line, the units times the rate do not give the amount on the bill.",
    "A3": 'The units on the "Uniform Quarterly Adjustment" lines do not add up to the units used.',
    "A4": "One of the totals on the bill does not match the numbers it is made of.",
    "A5": "A late payment surcharge, or the amount payable with it, does not add up.",
    "R1": "The rate or the units of one line are different from the official tariff.",
    "R2": "The fixed charge is different from the official tariff or from the sanctioned load.",
    "M1": M1_SENTENCE,
    "M2": ("The number of months on the bill does not look right. Please tell me which period I was"
           " billed for."),
}


def point_text(bill: BillRecord, check_id: str, number: int, part: CheckPart) -> str:
    """One point of the message; without numbers if one of them is missing."""
    try:
        return SENTENCES[check_id](bill, number, part)
    except NumberMissing:
        return WITHOUT_NUMBERS[check_id]


# --- the whole message ---


def find_points(bill: BillRecord, report: CheckReport) -> list[str]:
    """One sentence per flagged part of a flagged check, in the report's order."""
    return [point_text(bill, check.id, number, part)
            for check in report.checks if check.status == WARN
            for number, part in enumerate(check.parts) if part.status == WARN]


def tariff_paragraph(report: CheckReport) -> str | None:
    """Which official tariff was used and what it gives, or None.

    Only when a rate check is flagged. The rupees are added only when they
    could be worked out and differ by more than Rs 1. The tax estimate of the
    comparison is left out on purpose.
    """
    rate_flagged = any(check.id in ("R1", "R2") and check.status == WARN
                       for check in report.checks)
    if not rate_flagged or report.tariff is None:
        return None
    text = f"I compared the bill with the official tariff: {report.tariff.source_title}."
    if report.comparison is None:
        return text
    whole = report.comparison.total
    if abs(whole.difference) <= MONEY_TOLERANCE_RS:
        return text
    # difference = bill - official, so above 0 the official total is less.
    word = "less" if whole.difference > 0 else "more"
    return (f"{text} The fixed and unit charges on the bill are {money(whole.charged)} before"
            f" taxes. With the official rates I get {money(whole.expected)}, which is"
            f" {money(abs(whole.difference))} {word}.")


def write_draft(bill: BillRecord, report: CheckReport) -> ComplaintDraft | NothingFlagged:
    """The message for this bill, or "nothing flagged" if no check is worth checking.

    report must be the report of this very bill (run_checks).
    Example: a bill whose only flagged part is a rate of 25 where the table
    gives 20 -> a draft with points 1 and the sentence 'On the line "...", the
    bill charges Rs 25.00 per unit. The official rate is Rs 20.00.'
    """
    points = find_points(bill, report)
    if not points:
        return NothingFlagged(status="nothing_flagged", message=NOTHING_FLAGGED)

    month = month_text(bill.bill_month)
    if len(points) == 1:
        opening, findings, question = "one thing did", points[0], "check this"
    else:
        # No count here: the result page counts checks and this list counts
        # points, and two different numbers would confuse people.
        opening, question = "some things did", "check these points"
        findings = "\n".join(f"{number}. {point}" for number, point in enumerate(points, start=1))

    paragraphs = [
        "Dear K-Electric Customer Care,",
        f"I am writing about my electricity bill for {month}. When I went through it, {opening}"
        " not look right to me:",
        findings,
        tariff_paragraph(report),
        f"Could you please {question} and let me know the result? If something needs to be"
        " corrected, please send me a corrected bill.",
        SIGNATURE,
    ]
    comparison = report.comparison
    return ComplaintDraft(
        status="draft",
        subject=f"Question about my electricity bill for {month}",
        body="\n\n".join(paragraph for paragraph in paragraphs if paragraph is not None),
        points=len(points),
        may_go_up=comparison is not None and comparison.total.difference < -MONEY_TOLERANCE_RS,
    )
