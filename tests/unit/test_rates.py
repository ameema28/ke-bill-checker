"""Rate checks R1, R2 and expected vs charged (app/services/rates.py, F4 AC3-AC13).

Every bill here is the invented clean bill of test_checks.py, checked against
the MADE-UP tariff in tests/fakes.py (round numbers, not the official rates),
so each sum can be redone by hand and a new real tariff cannot break these
tests (AC15). Made-up unprotected slabs: up to 100 at 10 (fixed 100/kW), 200
at 20 (400), 300 at 30 (500), 700 at 40 (600), above at 50 (700). Protected:
up to 100 at 5 (50), 200 at 8 (80). Lifeline rates 2 and 3. Load limit 5 kW.

Only dev-09 and dev-10 use golden values and the real file, for the
numbers written in AC12.
"""
import ast
import copy
from pathlib import Path

import pytest

from app.schemas import BillRecord
from app.services import rates
from app.services.compare import CANT_CHECK, OK, WARN, make_part
from app.services.rates import (
    LOAD_TOLERANCE_KW,
    PROTECTED_NOTE,
    RATE_DECIMALS,
    RATE_TOLERANCE,
    check_rates,
    is_protected_label,
    is_residential,
    tax_estimate,
)
from app.services.tariff import load_tariffs
from tests.fakes import golden_case, made_up_tariffs
from tests.unit.test_checks import CLEAN

TARIFFS = made_up_tariffs()
FIXED, VARIABLE = 0, 1  # positions of the two rows in CLEAN's charge_rows


def rate_bill(units=200, rate=20.0, fixed_rate=400.0, **changes) -> dict:
    """The clean bill (200 units at 20, 1 kW at 400) with other units or rates.

    The meter units, the variable row's units and the readings move together,
    so A1 stays quiet; amounts follow units x rate.
    """
    bill = copy.deepcopy(CLEAN)
    bill["meter_rows"][0].update(current_reading=1000 + units, units_kwh=units)
    bill["charge_rows"][VARIABLE].update(units=units, rate=rate, amount=round(units * rate, 2))
    bill["charge_rows"][FIXED].update(rate=fixed_rate, amount=fixed_rate)
    bill.update(changes)
    return bill


def protected_bill(first=(100, 5.0), second=(60, 8.0), fixed_rate=80.0, units=160) -> dict:
    """A protected bill: two variable rows, labelled (Protected)."""
    bill = rate_bill(units=units, fixed_rate=fixed_rate)
    rows = [
        {"kind": "variable", "label": "Variable Upto 100 Units (Protected)", "units": first[0],
         "rate": first[1], "amount": round(first[0] * first[1], 2)},
    ]
    if second is not None:
        rows.append({"kind": "variable", "label": "Variable Upto 200 Units (Protected)",
                     "units": second[0], "rate": second[1],
                     "amount": round(second[0] * second[1], 2)})
    bill["charge_rows"][VARIABLE:VARIABLE + 1] = rows
    return bill


def run(data: dict, book=TARIFFS):
    return check_rates(BillRecord.model_validate(data), book)


def statuses(report) -> tuple[str, str]:
    return report.r1.status, report.r2.status


# --- the clean bill ---


def test_the_clean_bill_passes_r1_and_r2():
    report = run(rate_bill())

    assert statuses(report) == (OK, OK)
    assert report.tariff.id == "TEST-ROUND-NUMBERS"
    assert report.tariff.category == "unprotected"


# --- AC3: tariff code ---


@pytest.mark.parametrize("code, accepted", [
    ("Residential A1-R", True),
    ("Residential A1\u2013R", True),  # en dash, as a PDF or a phone may type it
    ("A1-R", True),
    ("a1r", True),
    ("RESIDENTIAL A1R", True),
    ("residential a-1 r", True),
    ("  Residential   A1-R  ", True),
    ("Residential (A1-R)", True),
    ("Commercial A2-C", False),
    ("A2-C", False),
    ("Residential A1-R-X", False),
    ("Residential", False),
    ("", False),
    (None, False),
])
def test_is_residential(code, accepted):
    assert is_residential(code) == accepted


@pytest.mark.parametrize("code", [None, "Commercial A2-C"])
def test_a_bill_that_is_not_residential_is_not_rate_checked(code):
    report = run(rate_bill(tariff_code=code))

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert "not Residential A1-R" in report.r1.message
    assert report.tariff is None and report.comparison is None


# --- AC4: protected = the word on the bill ---


@pytest.mark.parametrize("label, protected", [
    ("Variable Upto 100 Units (Protected)", True),
    ("PROTECTED", True),
    ("protected", True),
    ("Variable (protected) upto 200", True),
    ("Unprotected", False),
    ("UNPROTECTED", False),
    ("Un-Protected", False),
    ("un protected", False),
    ("Non-Protected", False),
    ("Non Protected", False),
    ("nonprotected", False),
    ("Variable Upto 300 Units", False),
    ("", False),
])
def test_is_protected_label(label, protected):
    assert is_protected_label(label) == protected


def test_an_unprotected_label_uses_the_unprotected_table():
    data = rate_bill()
    data["charge_rows"][VARIABLE]["label"] = "Variable Upto 200 Units (Un-Protected)"

    report = run(data)

    assert statuses(report) == (OK, OK)
    assert report.tariff.category == "unprotected"


# --- AC2, AC3: when R1 and R2 cannot run ---


@pytest.mark.parametrize("changes, words", [
    ({"bill_month": None}, "bill month is missing"),
    ({"bill_month": "Abc-26"}, "not a month we recognise"),
    ({"bill_month": "Jan-27"}, "Rate rules for this bill month are not loaded."),
    ({"bill_month": "Dec-25"}, "Rate rules for this bill month are not loaded."),
    ({"sanctioned_load_kw": 5}, "5 kW or more"),
    ({"sanctioned_load_kw": 7.5}, "5 kW or more"),
    ({"meter_rows": []}, "units used are missing, 0 or below"),
])
def test_r1_and_r2_cant_check_with_one_plain_sentence(changes, words):
    report = run(rate_bill(**changes))

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert words in report.r1.message
    assert report.r1.message == report.r2.message
    assert report.r1.parts == [] and report.r2.parts == []
    assert report.tariff is None and report.comparison is None


@pytest.mark.parametrize("units", [None, 0, -5])
def test_missing_zero_or_negative_units_cant_check(units):
    data = rate_bill()
    data["meter_rows"][0]["units_kwh"] = units

    report = run(data)

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert "units used are missing" in report.r1.message


def test_a_load_just_below_the_limit_is_checked():
    data = rate_bill(sanctioned_load_kw=4.99)
    data["charge_rows"][FIXED].update(units=4.99, amount=round(4.99 * 400, 2))

    assert statuses(run(data)) == (OK, OK)


@pytest.mark.parametrize("label", ["Variable Lifeline Upto 50 Units", "LIFE LINE consumer"])
def test_a_lifeline_label_is_not_rate_checked(label):
    data = rate_bill()
    data["charge_rows"][VARIABLE]["label"] = label

    report = run(data)

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert "lifeline" in report.r1.message


@pytest.mark.parametrize("lifeline_rate", [2.0, 3.0, 3.004])
def test_a_small_unprotected_bill_at_a_lifeline_rate_is_not_rate_checked(lifeline_rate):
    report = run(rate_bill(units=80, rate=lifeline_rate, fixed_rate=100.0))

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert "lifeline" in report.r1.message


def test_a_lifeline_rate_above_the_first_slab_is_just_a_wrong_rate():
    # 150 units cannot be a lifeline bill, so the rate is compared (and differs).
    assert run(rate_bill(units=150, rate=2.0)).r1.status == WARN


def test_a_protected_bill_above_the_protected_slabs_is_not_rate_checked():
    report = run(protected_bill(first=(100, 5.0), second=(101, 8.0), units=201))

    assert statuses(report) == (CANT_CHECK, CANT_CHECK)
    assert "says Protected, but the units are above 200" in report.r1.message
    assert "no protected rate" in report.r1.message


def test_a_missing_sanctioned_load_does_not_stop_r1():
    report = run(rate_bill(sanctioned_load_kw=None))

    assert report.r1.status == OK
    assert report.r2.status == CANT_CHECK
    kw_part = report.r2.parts[1]
    assert (kw_part.status, kw_part.printed, kw_part.expected) == (CANT_CHECK, 1.0, None)
    assert report.r2.parts[0].status == OK  # the Rs/kW part still ran
    assert report.comparison is None


# --- AC5: the slab comes from the sum of the meter units ---


@pytest.mark.parametrize("units, rate, fixed_rate", [
    (100, 10.0, 100.0), (101, 20.0, 400.0), (200, 20.0, 400.0), (201, 30.0, 500.0),
    (300, 30.0, 500.0), (301, 40.0, 600.0), (700, 40.0, 600.0), (701, 50.0, 700.0),
])
def test_slab_edges(units, rate, fixed_rate):
    report = run(rate_bill(units=units, rate=rate, fixed_rate=fixed_rate))

    assert statuses(report) == (OK, OK)


def test_one_slab_too_low_is_worth_checking():
    # 201 units belong to the 300 slab (30), not the 200 slab (20).
    report = run(rate_bill(units=201, rate=20.0, fixed_rate=500.0))

    assert report.r1.status == WARN
    rate_part = report.r1.parts[0]
    assert (rate_part.printed, rate_part.expected, rate_part.difference) == (20.0, 30.0, -10.0)


def test_units_from_two_meter_rows_are_added():
    data = rate_bill(units=250, rate=30.0, fixed_rate=500.0)
    data["meter_rows"] = [{"register_name": "Energy", "units_kwh": 150},
                          {"register_name": "Energy", "units_kwh": 100}]

    assert statuses(run(data)) == (OK, OK)


# --- AC7: R1 pairs rows with the official lines in order ---


def test_protected_bill_with_two_rows_matches_two_lines():
    report = run(protected_bill())

    assert statuses(report) == (OK, OK)
    assert report.tariff.category == "protected"
    assert [part.label for part in report.r1.parts] == [
        "Variable Upto 100 Units (Protected): rate", "Variable Upto 100 Units (Protected): units",
        "Variable Upto 200 Units (Protected): rate", "Variable Upto 200 Units (Protected): units",
    ]


def test_protected_bill_in_the_first_slab_has_one_line():
    report = run(protected_bill(first=(80, 5.0), second=None, fixed_rate=50.0, units=80))

    assert statuses(report) == (OK, OK)
    assert len(report.r1.parts) == 2


def swapped(data):
    """The two variable rows in the other order."""
    rows = data["charge_rows"]
    rows[VARIABLE], rows[VARIABLE + 1] = rows[VARIABLE + 1], rows[VARIABLE]
    return data


def test_protected_rows_in_the_other_order_are_ok():
    # Fix of 25 Dec 2026: the rows sorted by rate match the official lines.
    report = run(swapped(protected_bill()))

    assert report.r1.status == OK
    assert report.r1.parts[0].label == "Variable Upto 100 Units (Protected): rate"


def test_a_really_wrong_rate_still_warns_in_printed_order():
    # 60 units at 9 instead of 8, printed first: sorting cannot make it ok.
    report = run(swapped(protected_bill(second=(60, 9.0))))

    assert report.r1.status == WARN
    assert report.r1.parts[0].label == "Variable Upto 200 Units (Protected): rate"


def test_sorting_is_used_only_when_every_part_is_ok():
    # Swapped, and 63 units where the table gives 60 (meter 160): even sorted,
    # one part warns, so the printed order stays.
    report = run(swapped(protected_bill(second=(63, 8.0))))

    assert report.r1.status == WARN
    assert report.r1.parts[0].label == "Variable Upto 200 Units (Protected): rate"


def test_dev_03_with_its_variable_rows_swapped_is_r1_ok():
    def swap(data):
        rows = data["charge_rows"]
        rows[1], rows[2] = rows[2], rows[1]

    report = check_rates(golden_bill("dev-03", swap), load_tariffs())

    assert report.r1.status == OK


def test_a_missing_row_gives_a_cant_check_part():
    # One row of 160 units at 8, where the table gives 100 at 5 and 60 at 8.
    report = run(protected_bill(first=(160, 8.0), second=None))

    assert report.r1.status == WARN  # rate 8 vs 5, units 160 vs 100
    last = report.r1.parts[-1]
    assert last.label == "Official line 2: no matching variable row on the bill"
    assert last.status == CANT_CHECK


def test_an_extra_row_gives_a_cant_check_part():
    data = rate_bill()
    data["charge_rows"].insert(VARIABLE + 1, {"kind": "variable", "label": "Variable extra",
                                              "units": 10, "rate": 20, "amount": 200.0})

    report = run(data)

    assert report.r1.status == CANT_CHECK
    assert report.r1.parts[-1].label == "Variable extra: no matching line in the official table"


def test_no_variable_row_cant_check():
    data = rate_bill()
    del data["charge_rows"][VARIABLE]

    report = run(data)

    assert report.r1.status == CANT_CHECK
    assert "No variable charge row" in report.r1.message


def test_r1_does_not_compare_amounts():
    # The amount is A2's job: a wrong amount with the right rate is R1 ok.
    data = rate_bill()
    data["charge_rows"][VARIABLE]["amount"] = 4500.0

    assert run(data).r1.status == OK


def test_a_blank_label_gets_a_row_number():
    data = rate_bill(rate=21.0)
    data["charge_rows"][VARIABLE]["label"] = "  "

    assert run(data).r1.parts[0].label == "Variable row 1: rate"


# --- AC9: rates keep 4 decimals ---


def test_rate_constants():
    assert RATE_TOLERANCE == 0.005
    assert RATE_DECIMALS == 4
    assert LOAD_TOLERANCE_KW == 0.01


@pytest.mark.parametrize("printed, status", [
    (33.1000, OK), (33.10, OK), (33.105, OK), (33.095, OK),
    (33.1051, WARN), (33.0949, WARN), (34.05, WARN),
])
def test_rate_comparison_with_four_decimals(printed, status):
    # Plain numbers, no tariff: the comparison rule itself.
    part = make_part("rate", printed, 33.10, RATE_TOLERANCE, RATE_DECIMALS)

    assert part.status == status


def test_a_rate_part_shows_four_decimals():
    part = run(rate_bill(rate=20.1234)).r1.parts[0]

    assert (part.printed, part.expected, part.difference) == (20.1234, 20.0, 0.1234)


# --- AC8: R2 ---


def test_no_fixed_row_cant_check():
    data = rate_bill()
    del data["charge_rows"][FIXED]

    report = run(data)

    assert report.r2.status == CANT_CHECK
    assert "No Fixed Charges row" in report.r2.message


def test_two_fixed_rows_cant_check():
    data = rate_bill()
    data["charge_rows"].insert(0, copy.deepcopy(data["charge_rows"][FIXED]))

    report = run(data)

    assert report.r2.status == CANT_CHECK
    assert "more than one Fixed Charges row" in report.r2.message


def test_a_wrong_fixed_rate_is_worth_checking():
    report = run(rate_bill(fixed_rate=450.0))

    assert report.r2.status == WARN
    part = report.r2.parts[0]
    assert (part.printed, part.expected, part.difference) == (450.0, 400.0, 50.0)


@pytest.mark.parametrize("kw, status", [(1.0, OK), (1.01, OK), (0.99, OK), (1.02, WARN),
                                        (2.0, WARN)])
def test_fixed_kw_against_the_sanctioned_load(kw, status):
    data = rate_bill()
    data["charge_rows"][FIXED]["units"] = kw

    assert run(data).r2.parts[1].status == status


# --- AC11, AC12: expected vs charged ---


def test_comparison_of_a_clean_bill():
    comparison = run(rate_bill()).comparison

    assert comparison.fixed.model_dump() == {"charged": 400.0, "expected": 400.0, "difference": 0.0}
    assert comparison.variable.model_dump() == {"charged": 4000.0, "expected": 4000.0,
                                                "difference": 0.0}
    assert comparison.total.model_dump() == {"charged": 4400.0, "expected": 4400.0,
                                             "difference": 0.0}
    assert comparison.tax_estimate is None


def test_comparison_of_a_wrong_rate_with_the_estimate():
    # 200 units at 25 instead of 20: charged 5000, expected 4000.
    # Estimate: 1000 x (950 taxes - 50 MUCT) / 5090 = 176.82
    comparison = run(rate_bill(rate=25.0)).comparison

    assert comparison.variable.difference == 1000.0
    assert comparison.total.model_dump() == {"charged": 5400.0, "expected": 4400.0,
                                             "difference": 1000.0}
    assert comparison.tax_estimate == 176.82


def test_comparison_of_a_protected_bill():
    comparison = run(protected_bill()).comparison

    assert comparison.fixed.expected == 80.0
    assert comparison.variable.expected == 980.0  # 100 x 5 + 60 x 8


def test_fixed_expected_uses_the_sanctioned_load():
    data = rate_bill(sanctioned_load_kw=2)
    data["charge_rows"][FIXED].update(units=2, amount=800.0)

    assert run(data).comparison.fixed.model_dump() == {"charged": 800.0, "expected": 800.0,
                                                       "difference": 0.0}


def drop_fixed(data):
    del data["charge_rows"][FIXED]


def two_fixed(data):
    data["charge_rows"].insert(0, copy.deepcopy(data["charge_rows"][FIXED]))


def fixed_without_amount(data):
    data["charge_rows"][FIXED]["amount"] = None


def drop_variable(data):
    del data["charge_rows"][VARIABLE]


def no_load(data):
    data["sanctioned_load_kw"] = None


@pytest.mark.parametrize("edit", [drop_fixed, two_fixed, fixed_without_amount, drop_variable,
                                  no_load])
def test_comparison_is_null_without_every_number(edit):
    data = rate_bill()
    edit(data)

    assert run(data).comparison is None


def test_comparison_never_adds_up_a_partial_list():
    # One of two variable rows has no amount: no comparison at all.
    data = protected_bill()
    data["charge_rows"][VARIABLE + 1]["amount"] = None

    assert run(data).comparison is None


def test_comparison_is_null_when_a_variable_row_is_missing():
    # Fix of 25 Dec 2026: protected 160 units with only the first row (100 at 5).
    # The rows cover 100 units, the meter 160: no false difference of -480.
    report = run(protected_bill(second=None))

    assert report.comparison is None
    assert report.tariff is not None  # the tariff was used; only the rupees are missing


def test_comparison_is_null_when_variable_units_are_missing():
    data = rate_bill()
    data["charge_rows"][VARIABLE]["units"] = None

    assert run(data).comparison is None


@pytest.mark.parametrize("row_units, shown", [(199, True), (201, True), (198.99, False),
                                              (201.01, False)])
def test_variable_units_must_add_up_to_the_meter_units(row_units, shown):
    data = rate_bill()
    data["charge_rows"][VARIABLE]["units"] = row_units

    assert (run(data).comparison is not None) == shown


def test_one_row_with_all_the_units_still_gets_a_comparison():
    # Protected 160 units on one row at 8: the units add up, so the
    # difference is shown: 1280 charged, 100 x 5 + 60 x 8 = 980 expected.
    comparison = run(protected_bill(first=(160, 8.0), second=None)).comparison

    assert comparison.variable.model_dump() == {"charged": 1280.0, "expected": 980.0,
                                                "difference": 300.0}


def test_comparison_is_null_when_no_tariff_was_used():
    assert run(rate_bill(bill_month="Jan-27")).comparison is None


def estimate_bill(**changes) -> BillRecord:
    return BillRecord.model_validate(rate_bill(**changes))


@pytest.mark.parametrize("difference, estimate", [
    (1.0, None), (-1.0, None), (0.5, None), (0.0, None),  # Rs 1 or less: no estimate
    (1.01, 0.18), (-1.01, -0.18), (1000.0, 176.82), (-1000.0, -176.82),
])
def test_estimate_only_above_one_rupee_either_way(difference, estimate):
    assert tax_estimate(estimate_bill(), difference) == estimate


def test_estimate_without_a_muct_row_subtracts_nothing():
    bill = estimate_bill()
    bill = bill.model_copy(update={"tax_rows": bill.tax_rows[:2]})

    assert tax_estimate(bill, 1000.0) == round(1000 * 950 / 5090, 2)


def test_no_estimate_when_muct_has_no_amount():
    data = rate_bill()
    data["tax_rows"][2]["amount"] = None

    assert tax_estimate(BillRecord.model_validate(data), 1000.0) is None


@pytest.mark.parametrize("changes", [{"electricity_charges": None}, {"electricity_charges": 0.0},
                                     {"electricity_charges": -5.0}, {"taxes_and_duties": None}])
def test_no_estimate_without_usable_totals(changes):
    assert tax_estimate(estimate_bill(**changes), 1000.0) is None


def test_the_comparison_never_changes_a_status():
    # Same rate checks with and without the numbers the estimate needs.
    with_totals = run(rate_bill(rate=25.0))
    without_totals = run(rate_bill(rate=25.0, electricity_charges=None, taxes_and_duties=None))

    assert statuses(with_totals) == statuses(without_totals) == (WARN, OK)
    assert with_totals.comparison.tax_estimate is not None
    assert without_totals.comparison.tax_estimate is None


@pytest.mark.parametrize("case_id, difference, estimate", [
    ("dev-09", 840.0, 163.80),
    ("dev-10", 100.0, 19.50),
])
def test_ac12_numbers_with_the_golden_bills(case_id, difference, estimate):
    report = check_rates(BillRecord.model_validate(golden_case(case_id)["bill"]), load_tariffs())

    assert report.comparison.total.difference == difference
    assert report.comparison.tax_estimate == estimate


def golden_bill(case_id: str, edit=None) -> BillRecord:
    data = copy.deepcopy(golden_case(case_id)["bill"])
    if edit is not None:
        edit(data)
    return BillRecord.model_validate(data)


def test_dev_03_without_its_second_variable_row_has_no_comparison():
    def drop_second(data):
        del data["charge_rows"][2]  # "Variable Upto 200 Units (Protected)"

    report = check_rates(golden_bill("dev-03", drop_second), load_tariffs())

    assert report.comparison is None  # not the false -780.60


def test_dev_03_on_one_row_at_the_second_rate_shows_247():
    def one_row(data):
        del data["charge_rows"][2]
        data["charge_rows"][1].update(units=160, rate=13.01, amount=2081.60)

    report = check_rates(golden_bill("dev-03", one_row), load_tariffs())

    assert report.comparison.variable.difference == 247.0


def test_dev_09_total_charged_and_expected():
    report = check_rates(BillRecord.model_validate(golden_case("dev-09")["bill"]), load_tariffs())

    assert (report.comparison.total.charged, report.comparison.total.expected) == (9465.0, 8625.0)
    assert report.r1.parts[0].printed == 36.46


# --- AC13: wording ---

BANNED = ["error by k-electric", "overcharged", "refund", "proof"]


def all_rate_results():
    bills = [rate_bill(), rate_bill(rate=25.0, fixed_rate=450.0), rate_bill(bill_month=None),
             rate_bill(sanctioned_load_kw=None), protected_bill(first=(160, 8.0), second=None),
             rate_bill(tariff_code=None), rate_bill(units=80, rate=2.0, fixed_rate=100.0)]
    for data in bills:
        report = run(data)
        yield report.r1
        yield report.r2


def test_rate_warnings_say_official_table_misread_and_compare():
    warnings = [check for check in all_rate_results() if check.status == WARN]

    assert {check.id for check in warnings} == {"R1", "R2"}
    for check in warnings:
        assert "different from the official table we loaded" in check.message
        assert "misread" in check.message
        assert "compare it with your bill first" in check.message


def test_no_rate_sentence_blames_k_electric():
    for check in all_rate_results():
        for words in BANNED:
            assert words not in check.message.lower(), check.message
        for part in check.parts:
            assert all(words not in part.label.lower() for words in BANNED)


def test_r1_says_we_trust_the_protected_label_whenever_rates_were_compared():
    assert run(rate_bill()).r1.message.endswith(PROTECTED_NOTE)
    assert run(rate_bill(rate=25.0)).r1.message.endswith(PROTECTED_NOTE)
    assert run(protected_bill()).r1.message.endswith(PROTECTED_NOTE)
    # A check that could not use the tariff does not talk about the label.
    assert PROTECTED_NOTE not in run(rate_bill(bill_month=None)).r1.message


# --- ADR-020: rates live only in the tariff file; pure Python ---

SERVICES = Path(rates.__file__).resolve().parent


def per_unit_rates_in_the_file() -> set[float]:
    """The decimal per-unit rates of every version (10.54, 33.10, ...) and the
    lifeline rates. Not the fixed charges: 200 or 500 are normal numbers elsewhere."""
    found = set()
    for version in load_tariffs().root:
        for slab in version.protected + version.unprotected:
            found.add(slab.rate)
        found.update(version.lifeline_rates)
    return {rate for rate in found if rate != int(rate)}


def test_no_per_unit_rate_is_written_in_python_code():
    official = per_unit_rates_in_the_file()
    assert 33.1 in official and 10.54 in official  # the scan looks for the right numbers

    for path in SERVICES.rglob("*.py"):
        numbers = {node.value for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                   if isinstance(node, ast.Constant) and isinstance(node.value, float)}
        assert not numbers & official, (path.name, numbers & official)


def test_rates_module_imports_no_web_framework_or_database():
    source = Path(rates.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])

    # No "logging" among the imports: nothing a user sent can reach a log from here.
    assert imported <= {"app", "re", "itertools", "typing"}
    assert "print(" not in source
