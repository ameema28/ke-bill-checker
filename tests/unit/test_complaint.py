"""Unit tests for the message to K-Electric (app/services/complaint.py).

AC numbers refer to docs/REQUIREMENTS.md, section F5. Most bills here are the
invented clean bill of test_checks.py with one or more numbers changed on
purpose, checked with the made-up tariff (20 per unit and 400 per kW for
101-200 units). The dev cases of the golden set use the real tariff file.
"""
import copy
import re
from decimal import Decimal

import pytest

from app.schemas import BillRecord, RowKind
from app.services.checks import run_checks
from app.services.complaint import (
    LONGEST_LABEL,
    NOTHING_FLAGGED,
    SENTENCES,
    WITHOUT_NUMBERS,
    clean_label,
    kilowatts,
    money,
    month_text,
    plain,
    rate,
    units,
    write_draft,
)
from app.services.tariff import load_tariffs
from tests.fakes import REPO_ROOT, golden_case, made_up_tariffs
from tests.unit.test_checks import CLEAN

MADE_UP = made_up_tariffs()
REAL = load_tariffs(REPO_ROOT / "tariffs" / "ke_residential.yaml")

# The dev cases with exactly one flagged part (dev-12 and dev-15 are refused,
# dev-13 and dev-14 are no KE bill, dev-01 to dev-03 are clean).
FLAGGED_DEV_CASES = ["dev-04", "dev-05", "dev-06", "dev-07", "dev-08", "dev-09", "dev-10", "dev-11"]

FORBIDDEN_WORDS = ("error by k-electric", "overcharged", "undercharged", "refund", "proof",
                   "guaranteed", "fraud", "illegal")

ENDING = """Thank you,
[your name]
Account number: [your account number]
Phone: [your phone number]"""


def changed_bill(edit) -> BillRecord:
    """The clean invented bill, changed by `edit` (a function that changes the dict)."""
    data = copy.deepcopy(CLEAN)
    edit(data)
    return BillRecord.model_validate(data)


def dev_bill(case_id: str, edit=None) -> BillRecord:
    assert case_id.startswith("dev-")  # never a held-out case
    data = copy.deepcopy(golden_case(case_id)["bill"])
    if edit is not None:
        edit(data)
    return BillRecord.model_validate(data)


def draft_for(bill: BillRecord, tariffs=MADE_UP):
    report = run_checks(bill, tariffs)
    return write_draft(bill, report), report


def draft_of(edit):
    return draft_for(changed_bill(edit))[0]


def points_of(draft) -> list[str]:
    """The point sentences of a message, without their numbering."""
    lines = draft.body.split("\n\n")[2].split("\n")
    if len(lines) == 1:
        return lines
    for number, line in enumerate(lines, start=1):
        assert line.startswith(f"{number}. ")
    return [line.split(". ", 1)[1] for line in lines]


# --- the exact messages ---


def test_the_exact_message_for_dev_09():
    draft, _ = draft_for(dev_bill("dev-09"), REAL)

    assert draft.status == "draft"
    assert draft.points == 1
    assert draft.may_go_up is False
    assert draft.subject == "Question about my electricity bill for October 2026"
    assert draft.body == """Dear K-Electric Customer Care,

I am writing about my electricity bill for October 2026. When I went through it, one thing did not look right to me:

On the line "Variable Upto 300 Units", the bill charges Rs 36.46 per unit. The official rate is Rs 33.10.

I compared the bill with the official tariff: S.R.O. 279(I)/2026, Annex-C (Government of Pakistan, Ministry of Energy, 12 Feb 2026). The fixed and unit charges on the bill are Rs 9,465.00 before taxes. With the official rates I get Rs 8,625.00, which is Rs 840.00 less.

Could you please check this and let me know the result? If something needs to be corrected, please send me a corrected bill.

""" + ENDING


def three_things(data):
    """Units, a wrong amount on the fourth charge row, and the charge mode."""
    data["meter_rows"][0]["units_kwh"] = 201.5  # 1.5 more than the readings give
    data["charge_rows"][3]["amount"] = 25.0     # 120 x 0.25 = 30
    data["electricity_charges"] = 5085.0
    data["current_month_total"] = 6035.0
    data["amount_payable_within_due_date"] = 6035.0
    data["lps_5_amount"], data["lps_10_amount"] = 254.25, 508.5
    data["amount_payable_with_5_lps"], data["amount_payable_with_10_lps"] = 6289.25, 6543.5
    data["bill_charge_mode"] = "AVG"


def test_the_exact_message_with_several_points():
    draft = draft_of(three_things)

    # 201.5 units also differ from the adjustment units (A3), are above the
    # 101-200 slab (R1 units, R1 rate, R2 rate) and give another total.
    assert draft.points == 7
    assert draft.subject == "Question about my electricity bill for January 2026"
    assert draft.body == """Dear K-Electric Customer Care,

I am writing about my electricity bill for January 2026. When I went through it, some things did not look right to me:

1. The meter went from 1,000 to 1,200, which is 200 units, but the bill shows 201.5 units.
2. On the line "Uniform Quarterly Adjustment" (charge row 4), 120 units at Rs 0.25 comes to Rs 30.00, but the bill shows Rs 25.00. That is Rs 5.00 less.
3. The units on the "Uniform Quarterly Adjustment" lines add up to 200, but the bill shows 201.5 units used.
4. On the line "Variable Upto 200 Units", the bill charges Rs 20.00 per unit. The official rate is Rs 30.00.
5. On the line "Variable Upto 200 Units", the bill charges 200 units. By the official tariff it is 201.5 units.
6. The bill charges a fixed charge of Rs 400.00 per kW. The official rate is Rs 500.00.
7. The bill charge mode is not "NORM". Were my units read from the meter, or are they an estimate?

I compared the bill with the official tariff: Made-up tariff for tests.

Could you please check these points and let me know the result? If something needs to be corrected, please send me a corrected bill.

""" + ENDING


def test_nothing_flagged_gives_one_sentence_and_no_message():
    for bill, tariffs in ((changed_bill(lambda data: None), MADE_UP), (dev_bill("dev-01"), REAL)):
        draft, _ = draft_for(bill, tariffs)
        assert draft.model_dump() == {"status": "nothing_flagged", "message": NOTHING_FLAGGED}
    assert NOTHING_FLAGGED == ("Our checks flagged nothing on this bill, so there is nothing to"
                               " ask about.")


# --- every sentence of the table ---


def set_top(**changes):
    return lambda data: data.update(changes)


def set_row(position, **changes):
    return lambda data: data["charge_rows"][position].update(changes)


def set_meter(**changes):
    return lambda data: data["meter_rows"][0].update(changes)


def add_meter_row(previous, current, used):
    """A second meter row, as after a meter change in the middle of a month."""
    def edit(data):
        data["meter_rows"].append({"register_name": "Energy", "previous_reading": previous,
                                   "current_reading": current, "units_kwh": used})
    return edit


SENTENCE_CASES = {
    "A1": (set_meter(units_kwh=230),
           "The meter went from 1,000 to 1,200, which is 200 units, but the bill shows 230 units."),
    "A1 went down": (set_meter(previous_reading=900, current_reading=100),
                     "The current meter reading (100) is lower than the previous one (900). Was the"
                     " meter replaced, or is one of the readings wrong?"),
    "A1 went down, no units": (
        set_meter(previous_reading=900, current_reading=100, units_kwh=None),
        "The current meter reading (100) is lower than the previous one (900). Was the meter"
        " replaced, or is one of the readings wrong?"),
    "A1 second row": (add_meter_row(5000, 5010, 12),
                      "On meter row 2, the meter went from 5,000 to 5,010, which is 10 units, but"
                      " the bill shows 12 units."),
    "A1 second row went down": (
        add_meter_row(5000, 10, 0),
        "On meter row 2, the current meter reading (10) is lower than the previous one (5,000)."
        " Was the meter replaced, or is one of the readings wrong?"),
    "A2 more": (set_row(4, amount=350),
                'On the line "FCA Nov-25", 200 units at Rs 1.50 comes to Rs 300.00, but the bill'
                " shows Rs 350.00. That is Rs 50.00 more."),
    "A2 less": (set_row(4, amount=250.5),
                'On the line "FCA Nov-25", 200 units at Rs 1.50 comes to Rs 300.00, but the bill'
                " shows Rs 250.50. That is Rs 49.50 less."),
    "A2 fixed": (set_row(0, amount=450),
                 'On the line "Fixed Charges", 1 kW at Rs 400.00 comes to Rs 400.00, but the bill'
                 " shows Rs 450.00. That is Rs 50.00 more."),
    "A2 below zero": (set_row(2, amount=-47.25),
                      'On the line "Uniform Quarterly Adjustment" (charge row 3), 80 units at Rs'
                      " -0.50 comes to Rs -40.00, but the bill shows Rs -47.25. That is Rs 7.25"
                      " less."),
    "A2 no label": (set_row(4, label="  ", amount=350),
                    "On charge row 5, 200 units at Rs 1.50 comes to Rs 300.00, but the bill shows"
                    " Rs 350.00. That is Rs 50.00 more."),
    "A3": (set_row(3, units=135),
           'The units on the "Uniform Quarterly Adjustment" lines add up to 215, but the bill shows'
           " 200 units used."),
    "A4 charges more": (set_top(electricity_charges=5190),
                        "The charges listed on the bill add up to Rs 5,090.00, but"
                        ' "Electricity Charges" shows Rs 5,190.00. That is Rs 100.00 more.'),
    "A4 charges less": (set_top(electricity_charges=4990),
                        "The charges listed on the bill add up to Rs 5,090.00, but"
                        ' "Electricity Charges" shows Rs 4,990.00. That is Rs 100.00 less.'),
    "A4 taxes more": (set_top(taxes_and_duties=960),
                      'The taxes listed on the bill add up to Rs 950.00, but "Taxes and Duties"'
                      " shows Rs 960.00. That is Rs 10.00 more."),
    "A4 taxes less": (set_top(taxes_and_duties=940),
                      'The taxes listed on the bill add up to Rs 950.00, but "Taxes and Duties"'
                      " shows Rs 940.00. That is Rs 10.00 less."),
    "A4 month more": (set_top(current_month_total=6100),
                      '"Electricity Charges" and "Taxes and Duties" together come to Rs 6,040.00,'
                      " but the total for the month shows Rs 6,100.00. That is Rs 60.00 more."),
    "A4 month less": (set_top(current_month_total=6000),
                      '"Electricity Charges" and "Taxes and Duties" together come to Rs 6,040.00,'
                      " but the total for the month shows Rs 6,000.00. That is Rs 40.00 less."),
    "A4 payable more": (set_top(amount_payable_within_due_date=6050),
                        "The total for the month is Rs 6,040.00, but the amount payable within the"
                        " due date is Rs 6,050.00. That is Rs 10.00 more."),
    "A4 payable less": (set_top(amount_payable_within_due_date=6030),
                        "The total for the month is Rs 6,040.00, but the amount payable within the"
                        " due date is Rs 6,030.00. That is Rs 10.00 less."),
    "A5 5%": (set_top(lps_5_amount=250),
              '5% of "Electricity Charges" is Rs 254.50, but the 5% late payment surcharge shows Rs'
              " 250.00. That is Rs 4.50 less."),
    "A5 10%": (set_top(lps_10_amount=609),
               '10% of "Electricity Charges" is Rs 509.00, but the 10% late payment surcharge shows'
               " Rs 609.00. That is Rs 100.00 more."),
    "A5 payable 5%": (set_top(amount_payable_with_5_lps=6300),
                      "The amount payable within the due date plus the 5% late payment surcharge"
                      " comes to Rs 6,294.50, but the bill shows Rs 6,300.00. That is Rs 5.50"
                      " more."),
    "A5 payable 10%": (set_top(amount_payable_with_10_lps=6500),
                       "The amount payable within the due date plus the 10% late payment surcharge"
                       " comes to Rs 6,549.00, but the bill shows Rs 6,500.00. That is Rs 49.00"
                       " less."),
    "R1 rate": (set_row(1, rate=22.1234),
                'On the line "Variable Upto 200 Units", the bill charges Rs 22.1234 per unit. The'
                " official rate is Rs 20.00."),
    "R1 rate, no label": (set_row(1, rate=22, label=""),
                          "On charge row 2, the bill charges Rs 22.00 per unit. The official rate is"
                          " Rs 20.00."),
    "R1 units": (set_row(1, units=230),
                 'On the line "Variable Upto 200 Units", the bill charges 230 units. By the official'
                 " tariff it is 200 units."),
    "R2 rate": (set_row(0, rate=450),
                "The bill charges a fixed charge of Rs 450.00 per kW. The official rate is Rs"
                " 400.00."),
    "R2 kW": (set_top(sanctioned_load_kw=2.5),
              "The fixed charge is for 1 kW, but the sanctioned load on the bill is 2.5 kW."),
    "M1": (set_top(bill_charge_mode="AVG"),
           'The bill charge mode is not "NORM". Were my units read from the meter, or are they an'
           " estimate?"),
    "M2": (set_top(no_of_months=0),
           "The bill shows 0 as the number of months. Please tell me which period I was billed"
           " for."),
}


@pytest.mark.parametrize("name", SENTENCE_CASES)
def test_each_sentence_of_the_table(name):
    edit, sentence = SENTENCE_CASES[name]

    assert sentence in points_of(draft_of(edit))


def test_two_rows_with_the_same_label_are_told_apart():
    def both(data):
        set_row(2, amount=-50)(data)
        set_row(3, amount=20)(data)

    points = points_of(draft_of(both))

    assert points[0].startswith('On the line "Uniform Quarterly Adjustment" (charge row 3), 80 ')
    assert points[1].startswith('On the line "Uniform Quarterly Adjustment" (charge row 4), 120 ')


def test_a_protected_bill_names_the_second_variable_row():
    # dev-03 is a protected bill with two variable rows; only the second is wrong.
    def wrong_second_row(data):
        rows = [row for row in data["charge_rows"] if row["kind"] == "variable"]
        assert len(rows) == 2
        rows[1]["rate"] = 20.0

    bill = dev_bill("dev-03", wrong_second_row)
    draft, _ = draft_for(bill, REAL)
    second = bill.rows(RowKind.VARIABLE)[1]

    about_rate = [point for point in points_of(draft) if "per unit" in point]
    assert len(about_rate) == 1
    assert f'"{second.label}"' in about_rate[0]
    assert "the bill charges Rs 20.00 per unit." in about_rate[0]


# --- which parts become points (AC A5) ---


def test_every_check_id_has_a_sentence():
    ids = [check.id for check in run_checks(BillRecord.model_validate(CLEAN), MADE_UP).checks]

    assert list(SENTENCES) == ids
    assert list(WITHOUT_NUMBERS) == ids


def test_what_could_not_be_checked_is_never_mentioned():
    def edit(data):
        data["bill_charge_mode"] = None        # M1 can't check
        data["taxes_and_duties"] = None        # A4: two parts can't check
        data["charge_rows"][5]["rate"] = None  # A2: one row can't check
        data["charge_rows"][4]["amount"] = 350  # A2: one row flagged, A4 charges flagged

    draft, report = draft_for(changed_bill(edit))

    statuses = {check.id: check.status for check in report.checks}
    assert statuses["M1"] == "cant_check"
    assert [part.status for part in report.checks[1].parts].count("cant_check") == 1
    assert [part.status for part in report.checks[3].parts].count("cant_check") == 2
    assert draft.points == 2
    assert len(points_of(draft)) == 2
    assert "NORM" not in draft.body
    assert "Taxes and Duties" not in draft.body
    assert "PHL" not in draft.body


def test_a_bill_with_only_missing_numbers_gives_no_message():
    draft, report = draft_for(BillRecord())

    assert report.overall == "incomplete"
    assert draft.status == "nothing_flagged"


# --- missing numbers ---


@pytest.mark.parametrize("name", SENTENCE_CASES)
def test_a_missing_number_is_left_out_and_never_none(name):
    # A flagged part always has its numbers today. Here they are taken away on
    # purpose, and also from the bill, so nothing is left to print or guess.
    bill = changed_bill(SENTENCE_CASES[name][0])
    report = run_checks(bill, MADE_UP)
    for check in report.checks:
        for part in check.parts:
            part.printed = part.expected = part.difference = None
    for row in bill.charge_rows:
        row.units = row.rate = row.amount = None
    for row in bill.meter_rows:
        row.previous_reading = row.current_reading = row.units_kwh = None

    points = points_of(write_draft(bill, report))

    flagged = [check.id for check in report.checks for part in check.parts
               if check.status == "warn" and part.status == "warn"]
    assert points == [WITHOUT_NUMBERS[check_id] for check_id in flagged]
    assert not any("None" in point or re.search(r"\d", point) for point in points)


def test_a_report_that_names_a_row_we_do_not_have_raises_no_error():
    bill = changed_bill(set_row(4, amount=350))
    report = run_checks(bill, MADE_UP)
    bill.charge_rows = []
    bill.meter_rows = []

    assert WITHOUT_NUMBERS["A2"] in points_of(write_draft(bill, report))


# --- number formats (AC A6) ---


@pytest.mark.parametrize("value, text", [
    (8113, "Rs 8,113.00"), (-47.25, "Rs -47.25"), (0, "Rs 0.00"), (-0.001, "Rs 0.00"),
    (1234567.891, "Rs 1,234,567.89"), (0.125, "Rs 0.13"),  # a half goes up, as in the browser
])
def test_money(value, text):
    assert money(value) == text


@pytest.mark.parametrize("value, text", [
    (22.1, "Rs 22.10"), (0.1234, "Rs 0.1234"), (0.123, "Rs 0.123"), (350, "Rs 350.00"),
    (-0.45, "Rs -0.45"), (-0.00001, "Rs 0.00"), (1200.5, "Rs 1,200.50"), (0.12345, "Rs 0.1235"),
])
def test_rate(value, text):
    assert rate(value) == text


@pytest.mark.parametrize("value, text", [
    (17557.0, "17,557"), (104.5, "104.5"), (104.53, "104.53"), (100, "100"), (0, "0"),
    (-0.001, "0"), (-12, "-12"),
])
def test_plain(value, text):
    assert plain(value) == text


def test_units_and_kilowatts():
    assert [units(1), units(2), units(0), units(1.5)] == ["1 unit", "2 units", "0 units",
                                                         "1.5 units"]
    assert [kilowatts(2.0), kilowatts(1.5)] == ["2 kW", "1.5 kW"]


def test_one_unit_in_a_sentence():
    points = points_of(draft_of(set_meter(current_reading=1001, units_kwh=5)))

    assert points[0] == ("The meter went from 1,000 to 1,001, which is 1 unit, but the bill shows 5"
                         " units.")


# --- labels (AC A7) ---


def test_a_label_becomes_one_short_line():
    assert clean_label("  FCA \r\n\t Nov-25 ") == "FCA Nov-25"
    assert clean_label("FCA\u2028Nov\u202e-25\x00") == "FCA Nov -25"
    assert clean_label("x" * 500) == "x" * LONGEST_LABEL
    assert clean_label("x" * 59 + " y") == "x" * 59  # no space left at the cut
    assert clean_label(" \n ") == ""


def test_a_label_with_line_breaks_cannot_add_lines_to_the_message():
    label = "FCA\n\nDear Sir,\n1. Something else " + "very long " * 50

    draft = draft_of(set_row(4, label=label, amount=350))

    points = points_of(draft)  # also checks the numbering
    assert points[0].startswith('On the line "FCA Dear Sir, 1. Something else very long')
    assert len(points[0].split('"')[1]) <= LONGEST_LABEL


# --- the month (AC A10) ---


def test_month_text():
    assert month_text("Oct-26") == "October 2026"
    assert month_text("May-07") == "May 2007"
    assert month_text(None) == "[bill month]"
    assert month_text("Abc-26") == "Abc-26"


def test_no_bill_month_leaves_a_place_to_fill_in():
    def edit(data):
        data["bill_month"] = None
        data["bill_charge_mode"] = "AVG"

    draft = draft_of(edit)

    assert draft.subject == "Question about my electricity bill for [bill month]"
    assert "I am writing about my electricity bill for [bill month]. When" in draft.body


# --- the tariff paragraph (AC A9) and may_go_up (AC A2) ---


def test_the_tariff_paragraph_says_more_when_the_official_total_is_higher():
    # 200 units at 18 instead of 20: the bill is Rs 400 below the official rates.
    draft = draft_of(set_row(1, rate=18, amount=3600))

    assert ("I compared the bill with the official tariff: Made-up tariff for tests. The fixed and"
            " unit charges on the bill are Rs 4,000.00 before taxes. With the official rates I get"
            " Rs 4,400.00, which is Rs 400.00 more.\n\n") in draft.body
    assert draft.may_go_up is True


def test_the_tariff_paragraph_says_less_when_the_official_total_is_lower():
    draft = draft_of(set_row(1, rate=22, amount=4400))

    assert "With the official rates I get Rs 4,400.00, which is Rs 400.00 less.\n\n" in draft.body
    assert draft.may_go_up is False


def test_without_a_comparison_only_the_source_is_named():
    # The amount of the fixed row is missing, so no rupee total can be worked out.
    draft, report = draft_for(changed_bill(set_row(0, rate=450, amount=None)))

    assert report.comparison is None
    assert "official tariff: Made-up tariff for tests.\n\nCould you" in draft.body
    assert "before taxes" not in draft.body
    assert draft.may_go_up is False


def test_up_to_one_rupee_is_not_mentioned():
    # A wrong rate on the row, but the amount is only Rs 1 below the official one.
    draft, report = draft_for(changed_bill(set_row(1, rate=22, amount=3999)))

    assert report.comparison.total.difference == -1.0
    assert "official tariff: Made-up tariff for tests.\n\nCould you" in draft.body
    assert draft.may_go_up is False


def test_no_tariff_paragraph_when_only_other_checks_are_flagged():
    # Here the rupee totals differ (the amount is wrong), but R1 and R2 agree.
    draft, report = draft_for(changed_bill(set_row(1, amount=4500)))

    assert report.comparison.total.difference == 500.0
    assert "official tariff" not in draft.body


def test_may_go_up_does_not_need_a_flagged_rate():
    # The rate is right but the amount is too low: a correction would cost more.
    assert draft_of(set_row(1, amount=3500)).may_go_up is True


def test_the_tax_estimate_is_never_in_the_message():
    draft, report = draft_for(dev_bill("dev-09"), REAL)

    assert report.comparison.tax_estimate == 163.8
    assert "163.8" not in draft.body
    assert "estimate" not in draft.body.lower()


# --- grounding: where does every number come from? (AC A11) ---


def change(*edits):
    def edit(data):
        for one in edits:
            one(data)
    return edit


# Bills changed on purpose; several with many flagged parts at once.
CHANGED_BILLS = {name: case[0] for name, case in SENTENCE_CASES.items()}
CHANGED_BILLS.update({
    "three things": three_things,
    "every total wrong": set_top(electricity_charges=7123.45, taxes_and_duties=812.34,
                                 current_month_total=9001.23, amount_payable_within_due_date=8888,
                                 lps_5_amount=11.11, lps_10_amount=22.22,
                                 amount_payable_with_5_lps=33.33, amount_payable_with_10_lps=44.44),
    "every amount wrong": lambda data: [row.update(amount=row["amount"] + 17.17)
                                        for row in data["charge_rows"]],
    "below the official rates": change(set_row(1, rate=18.5, amount=3700), set_row(0, rate=399)),
    "wrong units and two meter rows": change(add_meter_row(70, 7, 3), set_meter(units_kwh=555)),
    "no month and an odd label": change(set_top(bill_month="Abc-26", no_of_months=0),
                                        set_row(4, label="FCA 77/x", amount=1.11)),
})

NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[Decimal]:
    return [Decimal(found.replace(",", "")) for found in NUMBER.findall(text)]


def is_from(number: Decimal, sources: list) -> bool:
    """True if the number is one of the sources, as money, a rate or a count is shown."""
    # Shown with 2 decimals, or up to 4 for a rate: that much may be rounded away.
    rounding = Decimal("0.005") if number == round(number, 2) else Decimal("0.00005")
    return any(source is not None and abs(number - Decimal(repr(float(source)))) <= rounding
               for source in sources)


def without_quoted_labels(text: str, bill: BillRecord) -> str:
    """The sentence without the bill's own labels (their numbers are from the bill)."""
    for row in bill.charge_rows:
        text = text.replace(f'"{clean_label(row.label)}"', "")
    return text


def sources_of(check_id: str, number: int, part, bill: BillRecord) -> list:
    """The only numbers that the sentence of this part may contain.

    Its own printed / expected / difference, the numbers of its own row, the
    5% and 10% of the surcharge rule, and the number of the row it names.
    """
    allowed = [part.printed, part.expected]
    if part.difference is not None:
        allowed.append(abs(part.difference))
    if check_id == "A1":
        row = bill.meter_rows[number]
        allowed += [row.previous_reading, row.current_reading]
        if len(bill.meter_rows) > 1:
            allowed.append(number + 1)
    if check_id == "A2":
        row = bill.charge_rows[number]
        allowed += [row.units, row.rate, number + 1]
    if check_id == "A5":
        allowed.append((5, 10)[number % 2])
    if check_id == "R1":
        variable = [position for position, row in enumerate(bill.charge_rows)
                    if row.kind == RowKind.VARIABLE]
        allowed.append(variable[number // 2] + 1)
    return allowed


def assert_grounded(bill: BillRecord, tariffs):
    draft, report = draft_for(bill, tariffs)
    flagged = [(check.id, number, part) for check in report.checks if check.status == "warn"
               for number, part in enumerate(check.parts) if part.status == "warn"]
    assert flagged, "this bill should have something flagged"

    # Every flagged part gives exactly one point, and nothing else does.
    points = points_of(draft)
    assert draft.points == len(points) == len(flagged)

    # Each point holds only the numbers of its own part and row.
    for point, (check_id, number, part) in zip(points, flagged):
        allowed = sources_of(check_id, number, part, bill)
        for found in numbers_in(without_quoted_labels(point, bill)):
            assert is_from(found, allowed), f"{found} in: {point}"

    # Outside the points: the year, the tariff's title and the two totals.
    # The tax estimate is not in this list, so it can never pass.
    rest = draft.body.replace(draft.body.split("\n\n")[2], "") + draft.subject
    rest = rest.replace(month_text(bill.bill_month), "")
    if report.tariff is not None:
        rest = rest.replace(report.tariff.source_title, "")
    allowed = []
    if report.comparison is not None:
        whole = report.comparison.total
        allowed = [whole.charged, whole.expected, abs(whole.difference)]
    for found in numbers_in(rest):
        assert is_from(found, allowed), f"{found} in the text around the points"
    return draft, report


@pytest.mark.parametrize("case_id", FLAGGED_DEV_CASES)
def test_grounding_of_each_flagged_dev_case(case_id):
    draft, _ = assert_grounded(dev_bill(case_id), REAL)

    assert draft.points == 1


@pytest.mark.parametrize("name", CHANGED_BILLS)
def test_grounding_of_bills_changed_on_purpose(name):
    assert_grounded(changed_bill(CHANGED_BILLS[name]), MADE_UP)


def test_the_grounding_test_itself_notices_a_strange_number():
    assert is_from(Decimal("8113.00"), [8113.0])
    assert is_from(Decimal("0.1235"), [0.12345])
    assert not is_from(Decimal("8113.02"), [8113.0])
    assert not is_from(Decimal("163.80"), [840.0, None])
    assert numbers_in("Rs -47.25, 17,557 and 3.") == [Decimal("-47.25"), Decimal("17557"),
                                                      Decimal("3")]


def test_the_flagged_dev_cases_are_all_of_them():
    """If this fails, FLAGGED_DEV_CASES above is no longer complete."""
    flagged = []
    for number in range(1, 16):
        case = golden_case(f"dev-{number:02d}")
        if case["expected"]["status"] == "report":
            report = run_checks(BillRecord.model_validate(case["bill"]), REAL)
            if report.overall == "worth_checking":
                flagged.append(case["id"])
    assert flagged == FLAGGED_DEV_CASES


# --- the message asks, it does not accuse (AC A12) ---


def test_no_forbidden_word_in_any_message():
    drafts = [draft_for(dev_bill(case_id), REAL)[0] for case_id in FLAGGED_DEV_CASES]
    drafts += [draft_of(edit) for edit in CHANGED_BILLS.values()]
    texts = [draft.subject + "\n" + draft.body for draft in drafts]
    texts += list(WITHOUT_NUMBERS.values()) + [NOTHING_FLAGGED]

    for text in texts:
        for word in FORBIDDEN_WORDS:
            assert word not in text.lower()
        assert "None" not in text


def test_the_module_writes_no_log_and_calls_nothing_outside():
    source = (REPO_ROOT / "app" / "services" / "complaint.py").read_text(encoding="utf-8")

    imported = re.findall(r"^(?:from|import) (\S+)", source, flags=re.MULTILINE)
    assert set(imported) == {"collections.abc", "decimal", "app.models.api", "app.schemas",
                             "app.services.compare", "app.services.tariff"}
    assert "print(" not in source
