"""Unit tests for the arithmetic checks (app/services/checks.py).

Every bill here uses INVENTED round numbers, not the golden set or a real
bill, so a reader can redo each sum by hand. AC numbers refer to
docs/REQUIREMENTS.md, section F3. The report also runs R1 and R2 (F4); here
they use the made-up tariff from tests/fakes.py (tests/unit/test_rates.py
tests them in detail).
"""
import ast
import copy
from pathlib import Path

import pytest

from app.schemas import BillRecord, DocumentType
from app.services import checks
from app.services.checks import (
    CANT_CHECK,
    MONEY_TOLERANCE_RS,
    OK,
    UNITS_TOLERANCE,
    WARN,
    close_enough,
    combine,
    find_refusal,
    is_small_due,
    make_part,
    run_checks,
    total,
)
from tests.fakes import made_up_tariffs

# The made-up tariff gives 20 per unit and 400 per kW for 101-200 units, so
# the clean bill below also passes R1 and R2.
TARIFFS = made_up_tariffs()

# An invented clean bill: every sum agrees.
#   charges 400 + 4000 - 40 + 30 + 300 + 400 = 5090.00
#   taxes   100 + 800 + 50                   =  950.00
#   total   5090 + 950                       = 6040.00
#   LPS 5% of 5090 = 254.50, 10% = 509.00
CLEAN = {
    "bill_month": "Jan-26",
    "tariff_code": "Residential A1-R",
    "sanctioned_load_kw": 1,
    "meter_rows": [{"register_name": "Energy", "previous_reading": 1000,
                    "current_reading": 1200, "units_kwh": 200}],
    "no_of_months": 1,
    "bill_charge_mode": "NORM",
    "charge_rows": [
        {"kind": "fixed", "label": "Fixed Charges", "units": 1, "rate": 400, "amount": 400.0},
        {"kind": "variable", "label": "Variable Upto 200 Units", "units": 200, "rate": 20,
         "amount": 4000.0},
        {"kind": "uqa", "label": "Uniform Quarterly Adjustment", "units": 80, "rate": -0.5,
         "amount": -40.0},
        {"kind": "uqa", "label": "Uniform Quarterly Adjustment", "units": 120, "rate": 0.25,
         "amount": 30.0},
        {"kind": "fca", "label": "FCA Nov-25", "units": 200, "rate": 1.5, "amount": 300.0},
        {"kind": "phl", "label": "Additional Surcharge (PHL)", "units": 200, "rate": 2,
         "amount": 400.0},
    ],
    "electricity_charges": 5090.0,
    "tax_rows": [
        {"kind": "electricity_duty", "label": "Electricity Duty", "amount": 100.0},
        {"kind": "sales_tax", "label": "Sales Tax", "amount": 800.0},
        {"kind": "muct", "label": "MUCT (KMC)", "amount": 50.0},
    ],
    "taxes_and_duties": 950.0,
    "current_month_total": 6040.0,
    "previous_dues": 0.0,
    "remaining_dues": 0.0,
    "amount_payable_within_due_date": 6040.0,
    "lps_5_amount": 254.5,
    "lps_10_amount": 509.0,
    "amount_payable_with_5_lps": 6294.5,
    "amount_payable_with_10_lps": 6549.0,
}

CHARGE_ROW_COUNT = len(CLEAN["charge_rows"])


def bill(edit=None) -> BillRecord:
    """The clean bill, changed by `edit` (a function that changes the dict)."""
    data = copy.deepcopy(CLEAN)
    if edit is not None:
        edit(data)
    return BillRecord.model_validate(data)


def setter(**changes):
    """An edit that sets top-level fields, e.g. setter(bill_charge_mode=None)."""
    return lambda data: data.update(changes)


def warn_parts(result):
    return [part for part in result.parts if part.status == WARN]


def test_the_invented_clean_bill_passes_every_check():
    report = run_checks(bill(), TARIFFS)

    assert [check.status for check in report.checks] == [OK] * 9
    assert report.overall == "ok"


# --- AC6: close_enough, the one comparison rule ---


@pytest.mark.parametrize(
    "printed, expected, status",
    [
        (100.0, 99.01, OK),    # 0.99 above
        (100.0, 99.0, OK),     # 1.00 above: still inside
        (100.0, 98.99, WARN),  # 1.01 above
        (99.01, 100.0, OK),    # 0.99 below
        (99.0, 100.0, OK),     # 1.00 below
        (98.99, 100.0, WARN),  # 1.01 below
        (0.0, 0.0, OK),        # a real zero is a number
        (None, 100.0, CANT_CHECK),
        (100.0, None, CANT_CHECK),
        (None, None, CANT_CHECK),
    ],
)
def test_close_enough(printed, expected, status):
    assert close_enough(printed, expected, MONEY_TOLERANCE_RS) == status


def test_tolerances_are_one():
    assert MONEY_TOLERANCE_RS == 1.0
    assert UNITS_TOLERANCE == 1.0


# Raw sums that sit on or near a half cent, where rounding used to split
# "our sum" and "difference" (fix of 25 Dec 2026).
HALF_CENT_SUMS = [514.525, 514.5249999, 514.5250001, 514.535, 514.515, 513.525, 515.535,
                  1.005, 2.675, 1000.005]


@pytest.mark.parametrize("raw_expected", HALF_CENT_SUMS)
def test_a_part_never_shows_three_numbers_that_disagree(raw_expected):
    part = make_part("FCA Jul-26", 514.53, raw_expected, MONEY_TOLERANCE_RS)

    assert part.expected == round(raw_expected, 2)
    # The difference shown is exactly "on the bill" minus "our sum" as shown.
    assert part.difference == round(part.printed - part.expected, 2)
    # And the status follows the difference shown.
    assert part.status == (OK if abs(part.difference) <= MONEY_TOLERANCE_RS else WARN)


def test_the_example_from_the_bug_report():
    part = make_part("FCA Jul-26", 514.53, 514.525, MONEY_TOLERANCE_RS)

    assert (part.expected, part.difference) in {(514.52, 0.01), (514.53, 0.0)}


# --- AC4: combine ---


@pytest.mark.parametrize(
    "statuses, combined",
    [
        ([OK, OK], OK),
        ([OK, WARN], WARN),
        ([CANT_CHECK, WARN], WARN),
        ([OK, CANT_CHECK], CANT_CHECK),
        ([], CANT_CHECK),
    ],
)
def test_combine(statuses, combined):
    assert combine(statuses) == combined


# --- AC7: missing is never zero ---


@pytest.mark.parametrize(
    "values, result",
    [([1.0, 2.5], 3.5), ([0.0, 0.0], 0.0), ([1.0, None], None), ([], None)],
)
def test_total(values, result):
    assert total(values) == result


@pytest.mark.parametrize(
    "due, small",
    [(0.0, True), (-0.45, True), (1.0, True), (-1.0, True), (1.01, False), (-1.01, False),
     (None, False)],
)
def test_is_small_due(due, small):
    assert is_small_due(due) is small


# --- AC8, A1: units = current - previous ---


@pytest.mark.parametrize(
    "units, status",
    [(200, OK), (201, OK), (199, OK), (201.01, WARN), (198.99, WARN)],
)
def test_a1_units_against_readings(units, status):
    result = checks.check_a1(bill(lambda d: d["meter_rows"][0].update(units_kwh=units)))

    assert result.status == status
    assert result.parts[0].label == "Meter row 1 (Energy): units"


def test_a1_missing_reading_cant_check():
    result = checks.check_a1(bill(lambda d: d["meter_rows"][0].update(current_reading=None)))

    assert result.status == CANT_CHECK


def test_a1_real_zeros_are_checked():
    result = checks.check_a1(bill(lambda d: d["meter_rows"][0].update(
        previous_reading=0, current_reading=0, units_kwh=0)))

    assert result.status == OK


def test_a1_current_below_previous_warns_with_the_meter_hint():
    # Even when the printed units match the negative difference.
    result = checks.check_a1(bill(lambda d: d["meter_rows"][0].update(
        previous_reading=1200, current_reading=1000, units_kwh=-200)))

    assert result.status == WARN
    assert "meter may have been replaced, or a reading misread" in result.message


def test_a1_no_meter_rows_cant_check():
    result = checks.check_a1(bill(lambda d: d.update(meter_rows=[])))

    assert result.status == CANT_CHECK
    assert result.parts == []


# --- AC8, A2: units x rate = amount ---


@pytest.mark.parametrize("offset, status", [
    (0.99, OK), (1.00, OK), (1.01, WARN), (-0.99, OK), (-1.00, OK), (-1.01, WARN),
])
def test_a2_amount_against_units_times_rate(offset, status):
    # The variable row: 200 x 20 = 4000.
    result = checks.check_a2(bill(lambda d: d["charge_rows"][1].update(amount=4000 + offset)))

    assert result.status == status
    assert result.parts[1].status == status
    assert result.parts[1].label == "Variable Upto 200 Units"


def test_a2_warn_part_carries_the_row_label_and_difference():
    result = checks.check_a2(bill(lambda d: d["charge_rows"][1].update(amount=4500.0)))

    [part] = warn_parts(result)
    assert part.label == "Variable Upto 200 Units"
    assert (part.printed, part.expected, part.difference) == (4500.0, 4000.0, 500.0)
    assert "misread" in result.message


@pytest.mark.parametrize("field", ["units", "rate", "amount"])
def test_a2_missing_number_cant_check(field):
    result = checks.check_a2(bill(lambda d: d["charge_rows"][1].update({field: None})))

    assert result.status == CANT_CHECK
    assert result.parts[1].status == CANT_CHECK


def test_a2_zero_units_and_zero_amount_are_checked():
    result = checks.check_a2(bill(lambda d: d["charge_rows"][1].update(units=0, amount=0.0)))

    assert result.parts[1].status == OK


def test_a2_ignores_tax_rows():
    result = checks.check_a2(bill())

    assert len(result.parts) == CHARGE_ROW_COUNT


def test_a2_no_charge_rows_cant_check():
    result = checks.check_a2(bill(lambda d: d.update(charge_rows=[])))

    assert result.status == CANT_CHECK


def test_a2_labels_used_twice_get_their_row_number():
    labels = [part.label for part in checks.check_a2(bill()).parts]

    assert labels == [
        "Fixed Charges",
        "Variable Upto 200 Units",
        "Uniform Quarterly Adjustment (row 3)",
        "Uniform Quarterly Adjustment (row 4)",
        "FCA Nov-25",
        "Additional Surcharge (PHL)",
    ]


def test_a2_blank_label_gets_its_row_number():
    result = checks.check_a2(bill(lambda d: d["charge_rows"][0].update(label="  ")))

    assert result.parts[0].label == "Charge row (row 1)"


# --- AC8, A3: UQA units = units used ---


@pytest.mark.parametrize("second_uqa_units, status", [
    (120, OK), (121, OK), (121.01, WARN), (118.99, WARN),
])
def test_a3_uqa_units_against_meter_units(second_uqa_units, status):
    result = checks.check_a3(bill(lambda d: d["charge_rows"][3].update(units=second_uqa_units)))

    assert result.status == status


def test_a3_no_uqa_row_cant_check():
    result = checks.check_a3(bill(lambda d: d.update(
        charge_rows=[row for row in d["charge_rows"] if row["kind"] != "uqa"])))

    assert result.status == CANT_CHECK
    assert "No Uniform Quarterly Adjustment row" in result.message


def test_a3_no_meter_rows_cant_check_never_compares_with_zero():
    result = checks.check_a3(bill(lambda d: d.update(meter_rows=[])))

    assert result.status == CANT_CHECK
    assert result.parts[0].expected is None


def test_a3_missing_uqa_units_cant_check():
    result = checks.check_a3(bill(lambda d: d["charge_rows"][2].update(units=None)))

    assert result.status == CANT_CHECK


def test_a3_real_zeros_are_checked():
    def zero_usage(d):
        d["meter_rows"][0].update(current_reading=1000, units_kwh=0)
        d["charge_rows"][2].update(units=0)
        d["charge_rows"][3].update(units=0)

    assert checks.check_a3(bill(zero_usage)).status == OK


# --- AC8, A4: rows add up to the totals ---


def test_a4_clean_bill_ok_with_four_parts():
    result = checks.check_a4(bill())

    assert result.status == OK
    assert [part.status for part in result.parts] == [OK] * 4


@pytest.mark.parametrize("charges, status", [
    (5091.0, OK), (5089.0, OK), (5091.01, WARN), (5088.99, WARN),
])
def test_a4_charge_rows_against_electricity_charges(charges, status):
    result = checks.check_a4(bill(setter(electricity_charges=charges)))

    assert result.parts[0].status == status
    assert "Electricity Charges" in result.parts[0].label


def test_a4_tax_rows_against_taxes_and_duties():
    result = checks.check_a4(bill(setter(taxes_and_duties=1000.0)))

    assert result.parts[1].status == WARN
    assert result.parts[1].label == "Tax rows add up to Taxes and Duties"


def test_a4_subtotals_against_the_month_total():
    result = checks.check_a4(bill(setter(current_month_total=6100.0)))

    assert result.parts[2].status == WARN


@pytest.mark.parametrize("rows", ["charge_rows", "tax_rows"])
def test_a4_no_rows_cant_check_not_a_warning_against_zero(rows):
    result = checks.check_a4(bill(lambda d: d.update({rows: []})))

    assert result.status == CANT_CHECK
    assert WARN not in [part.status for part in result.parts]


def test_a4_missing_subtotal_cant_check():
    result = checks.check_a4(bill(setter(electricity_charges=None)))

    assert result.status == CANT_CHECK
    assert "a number or a row is missing" in result.message


def rounded_payable_with_dues(due):
    """Month total 6040.45 (Electricity Duty 100.45), payable rounded to 6040, both dues = due."""
    def edit(d):
        d["tax_rows"][0]["amount"] = 100.45
        d.update(taxes_and_duties=950.45, current_month_total=6040.45,
                 amount_payable_within_due_date=6040.0,
                 amount_payable_with_5_lps=6294.5, amount_payable_with_10_lps=6549.0,
                 previous_dues=due, remaining_dues=due)
    return edit


def test_a4_small_dues_and_a_rounded_payable_are_ok():
    result = checks.check_a4(bill(rounded_payable_with_dues(-0.45)))

    assert result.status == OK
    payable = result.parts[3]
    assert (payable.printed, payable.expected, payable.difference) == (6040.0, 6040.45, -0.45)


@pytest.mark.parametrize("due", [1.0, -1.0])
def test_a4_dues_of_exactly_one_rupee_are_still_checked(due):
    result = checks.check_a4(bill(rounded_payable_with_dues(due)))

    assert result.parts[3].status == OK
    assert result.status == OK


@pytest.mark.parametrize("due", [1.01, -1.01, 5000.0])
def test_a4_larger_dues_cant_check_the_payable(due):
    result = checks.check_a4(bill(rounded_payable_with_dues(due)))

    assert result.parts[3].status == CANT_CHECK
    assert result.status == CANT_CHECK
    assert "we have not confirmed how earlier dues are added" in result.message
    # Only the payable was skipped, not because a number was missing.
    assert "missing" not in result.message


@pytest.mark.parametrize("field", ["previous_dues", "remaining_dues"])
def test_a4_missing_dues_cant_check_the_payable(field):
    result = checks.check_a4(bill(setter(**{field: None})))

    assert result.parts[3].status == CANT_CHECK
    assert "we have not confirmed how earlier dues are added" in result.message


def test_a4_payable_too_far_from_total_warns_with_small_dues():
    result = checks.check_a4(bill(setter(amount_payable_within_due_date=6041.01)))

    assert result.parts[3].status == WARN


# --- AC8, A5: late payment surcharge ---


def test_a5_clean_bill_ok():
    result = checks.check_a5(bill())

    assert result.status == OK
    assert [part.label for part in result.parts] == [
        "Late Payment Surcharge (5%)",
        "Late Payment Surcharge (10%)",
        "Amount Payable with 5% LPS",
        "Amount Payable with 10% LPS",
    ]


@pytest.mark.parametrize("lps_10, status", [
    (510.0, OK), (508.0, OK), (510.01, WARN), (507.99, WARN),
])
def test_a5_lps_10_against_ten_percent_of_charges(lps_10, status):
    # Keep "payable with 10%" consistent, so only the surcharge part moves.
    result = checks.check_a5(bill(setter(lps_10_amount=lps_10,
                                         amount_payable_with_10_lps=6040.0 + lps_10)))

    assert result.parts[1].status == status
    assert result.status == status


def test_a5_payable_with_lps_as_a_whole_rupee_is_ok():
    # 6040 + 254.29 = 6294.29; the bill prints 6295, 0.71 away.
    result = checks.check_a5(bill(setter(lps_5_amount=254.29, amount_payable_with_5_lps=6295.0)))

    assert result.parts[2].status == OK
    assert result.parts[2].difference == 0.71
    assert result.status == OK


def test_a5_payable_with_lps_too_far_warns():
    result = checks.check_a5(bill(setter(amount_payable_with_10_lps=6550.01)))

    assert result.parts[3].status == WARN


def test_a5_missing_charges_cant_check():
    result = checks.check_a5(bill(setter(electricity_charges=None)))

    assert result.status == CANT_CHECK


def test_a5_zero_surcharge_on_zero_charges_is_checked():
    result = checks.check_a5(bill(setter(electricity_charges=0.0, lps_5_amount=0.0,
                                         lps_10_amount=0.0, amount_payable_with_5_lps=6040.0,
                                         amount_payable_with_10_lps=6040.0)))

    assert result.status == OK


# --- AC8, M1 and M2 ---


@pytest.mark.parametrize("mode, status", [
    ("NORM", OK), (" norm ", OK), ("AVG", WARN), (None, CANT_CHECK),
    ("", CANT_CHECK), ("   ", CANT_CHECK),  # blank is missing, not "another value"
])
def test_m1_bill_charge_mode(mode, status):
    result = checks.check_m1(bill(setter(bill_charge_mode=mode)))

    assert result.status == status


def test_m1_warning_says_not_a_normal_reading():
    assert "not marked as a normal reading" in checks.check_m1(
        bill(setter(bill_charge_mode="AVG"))).message


@pytest.mark.parametrize("months, status", [(1, OK), (0, WARN), (None, CANT_CHECK)])
def test_m2_number_of_months(months, status):
    assert checks.check_m2(bill(setter(no_of_months=months))).status == status


# --- AC2: refusals ---


def tou_bill(months=1):
    return bill(lambda d: d.update(no_of_months=months, meter_rows=[
        {"register_name": "Energy - Off Peak", "previous_reading": 1, "current_reading": 2,
         "units_kwh": 1},
        {"register_name": "Energy - Peak", "previous_reading": 1, "current_reading": 2,
         "units_kwh": 1},
    ]))


@pytest.mark.parametrize(
    "document_type, the_bill, reason",
    [
        (DocumentType.NOT_A_BILL, None, "not_a_bill"),
        (DocumentType.NOT_A_BILL, tou_bill(), "not_a_bill"),  # order: not a bill first
        (DocumentType.OTHER_BILL, None, "not_ke"),
        (DocumentType.OTHER_BILL, tou_bill(2), "not_ke"),
        (DocumentType.KE_BILL, tou_bill(2), "tou"),  # ToU before multi-month
        (DocumentType.KE_BILL, bill(setter(no_of_months=2)), "multi_month"),
    ],
)
def test_refusals_in_order(document_type, the_bill, reason):
    refusal = find_refusal(document_type, the_bill)

    assert refusal.status == "refused"
    assert refusal.reason == reason
    assert refusal.message


@pytest.mark.parametrize("the_bill", [bill(), None])
def test_no_refusal_for_a_ke_bill(the_bill):
    # A KE bill without figures is not refused here; the route answers 422.
    assert find_refusal(DocumentType.KE_BILL, the_bill) is None


# --- AC3, AC5: the report ---


def test_report_lists_the_checks_in_order():
    report = run_checks(bill(), TARIFFS)

    assert report.status == "report"
    assert [check.id for check in report.checks] == ["A1", "A2", "A3", "A4", "A5", "R1", "R2",
                                                     "M1", "M2"]
    assert all(check.title and check.message for check in report.checks)


def test_any_warning_makes_the_bill_worth_checking():
    report = run_checks(bill(setter(bill_charge_mode="AVG", no_of_months=None)), TARIFFS)

    assert report.overall == "worth_checking"
    assert report.summary.startswith("1 of 9 checks is worth checking.")
    assert "1 could not run" in report.summary


def test_a_check_that_could_not_run_makes_the_bill_incomplete():
    report = run_checks(bill(setter(bill_charge_mode=None, no_of_months=None)), TARIFFS)

    assert report.overall == "incomplete"
    assert report.summary.startswith("2 of 9 checks could not run")


def test_an_empty_bill_is_never_called_ok():
    report = run_checks(BillRecord(), TARIFFS)

    assert report.overall == "incomplete"
    assert {check.status for check in report.checks} == {CANT_CHECK}


# --- AC15: wording ---

BANNED = ["error by k-electric", "overcharged", "proof"]


def every_report():
    """Reports whose checks are all ok, all warn, or all cant_check."""
    all_warn = bill(lambda d: (
        d["meter_rows"][0].update(units_kwh=999),
        d["charge_rows"][1].update(amount=1.0),
        d["charge_rows"][2].update(units=1),
        d.update(electricity_charges=1.0, lps_5_amount=1.0, bill_charge_mode="AVG",
                 no_of_months=0),
    ))
    # all_warn: 999 units fall in the made-up open slab (50 per unit, 700 per
    # kW), so the rate checks R1 and R2 warn too.
    return [run_checks(bill(), TARIFFS), run_checks(all_warn, TARIFFS),
            run_checks(BillRecord(), TARIFFS),
            run_checks(bill(setter(previous_dues=500.0)), TARIFFS)]


def test_every_warning_says_misread_and_compare_with_the_bill():
    warnings = [check for report in every_report() for check in report.checks
                if check.status == WARN]

    assert {check.id for check in warnings} == {"A1", "A2", "A3", "A4", "A5", "R1", "R2", "M1",
                                                "M2"}
    for check in warnings:
        assert "misread" in check.message, check.id
        assert "compare it with your bill first" in check.message, check.id


def test_no_sentence_blames_k_electric():
    sentences = [report.summary for report in every_report()]
    sentences += [check.message for report in every_report() for check in report.checks]
    sentences += list(checks.REFUSAL_MESSAGES.values())
    for sentence in sentences:
        for word in BANNED:
            assert word not in sentence.lower(), sentence


# --- ADR-019: pure Python ---


def test_checks_module_imports_no_web_framework_or_database():
    source = Path(checks.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])

    assert imported <= {"app"}
    assert "fastapi" not in source and "sqlalchemy" not in source
