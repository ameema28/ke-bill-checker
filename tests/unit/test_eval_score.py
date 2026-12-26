"""Unit tests for tools/eval_score.py: the field score, the check score, the report.

No AI call, no .env. The readings are golden values of DEV cases, changed by
hand where a test needs a mistake. Held-out cases are never used: the cases
are filtered by id before anything else looks at them.
AC numbers refer to docs/REQUIREMENTS.md, section E1.
"""
import copy
import json
import re

import pytest

from app.schemas import BillRecord
from app.services.checks import CANT_CHECK, OK, WARN
from app.services.tariff import load_tariffs
from tests.fakes import REPO_ROOT
from tools.eval_score import (
    GROUP_OF_FIELD,
    NO_RESULT,
    build_report,
    count_pairs,
    group_of,
    same_numbers,
    score_case,
    score_fields,
)
from tools.try_extract import expected_answer

TARIFFS = load_tariffs()


def load_dev_cases() -> list[dict]:
    text = (REPO_ROOT / "eval" / "golden_set_v1.json").read_text(encoding="utf-8")
    return [case for case in json.loads(text)["cases"] if case["id"].startswith("dev-")]


DEV_CASES = load_dev_cases()
BY_ID = {case["id"]: case for case in DEV_CASES}


def perfect_reading(case: dict) -> dict:
    """What a faultless AI returns: the golden values, but null where nothing is printed."""
    reading = copy.deepcopy(expected_answer(case))
    if reading["bill"] is not None:
        reading["bill"]["customer_type"] = None
        reading["bill"]["installation_date"] = None
    return reading


def score(case_id: str, change=None):
    """Score one dev case; `change` edits the perfect bill first."""
    reading = perfect_reading(BY_ID[case_id])
    if change is not None:
        change(reading["bill"])
    return score_case(BY_ID[case_id], reading, TARIFFS)


def one_try(**changes) -> dict:
    return {"provider": "gemini", "model": "gemini-3.8-flash", "outcome": "ok",
            "created_at": "2026-12-26T10:00:00+00:00", "latency_ms": 9000,
            "input_tokens": 2000, "output_tokens": 1000, "cost_usd": 0.00525, **changes}


def saved(readings: dict, status="finished", split="dev") -> dict:
    """A result file's content for these readings (None = a failed case)."""
    cases = []
    for case_id, reading in readings.items():
        case_status = "failed" if reading is None else "read"
        cases.append({"id": case_id, "status": case_status, "attempts": [{
            "started_at": "2026-12-26T10:00:00+00:00", "status": case_status,
            "image_sha256": "0" * 64, "read_by": None if reading is None else "gemini",
            "error": None, "result": reading, "tries": [one_try()]}]})
    return {
        "format": 1, "status": status, "runs": [], "cases": cases,
        "header": {
            "split": split, "tag": None if split == "dev" else "eval-v1",
            "started_at": "2026-12-26T10:00:00+00:00", "git_commit": "a" * 40,
            "tree_clean": True, "app_version": "0.6.0", "prompt_version": "extract-v1",
            "providers": [{"name": "gemini", "model": "gemini-3.8-flash"}],
            "max_output_tokens": 8000, "golden_sha256": "b" * 64,
            "tariff_ids": ["SRO"], "max_cost_usd": 0.25,
        },
    }


def report_for(data: dict, cases=None, scored_by="bbbbbbb") -> str:
    return build_report("dev-run1.json", data, cases or DEV_CASES, TARIFFS, scored_by)


# --- AC14: a perfect reading of every dev bill ---


def test_perfect_dev_readings_give_the_known_totals():
    scores = [score_case(case, perfect_reading(case), TARIFFS) for case in DEV_CASES]

    assert sum(s.fields.matching for s in scores) == sum(s.fields.total for s in scores) == 1251
    assert count_pairs(scores) == {(OK, OK): 91, (WARN, WARN): 8}
    reports = [s for s in scores if s.expects_report]
    refusals = [s for s in scores if not s.expects_report]
    assert (sum(s.overall_right() for s in reports), len(reports)) == (11, 11)
    assert (sum(s.refusal_right() for s in refusals), len(refusals)) == (4, 4)
    assert [s.row_named() for s in scores if s.row_named() is not None] == [True] * 3


def test_perfect_dev_report_text():
    text = report_for(saved({case["id"]: perfect_reading(case) for case in DEV_CASES}))

    for line in ("| All scored fields | 1251 of 1251 |", "| Printed fields only | 1159 of 1159 |",
                 "| Errors caught | 8 of 8 |", "| False alarms | 0 of 91 |",
                 "| Right row named | 3 of 3 |", "| Overall result right | 11 of 11 |",
                 "| Refusals right (status and reason) | 4 of 4 |"):
        assert line in text
    assert "used for tuning, not blind" in text
    assert "Can't check expected" not in text  # no dev case expects it


# --- fields (AC8) ---


def test_every_scored_schema_field_has_a_group():
    not_scored = {"customer_type", "installation_date", "previous_reading_date"}

    assert set(BillRecord.model_fields) - not_scored <= set(GROUP_OF_FIELD)
    assert group_of("bill.charge_rows[2].rate") == "Charge and tax rows"
    assert group_of("document_type") == "Header"
    with pytest.raises(KeyError):
        group_of("bill.a_new_field")


def test_group_totals_add_up_to_the_whole():
    for case in DEV_CASES:
        fields = score_fields(case, perfect_reading(case))
        assert sum(total for _, total in fields.groups.values()) == fields.total
        assert sum(right for right, _ in fields.groups.values()) == fields.matching


def test_a_wrong_digit_counts_in_its_own_group_only():
    fields = score("dev-01", lambda bill: bill["charge_rows"][2].update(rate=0.45)).fields

    assert (fields.matching, fields.total) == (98, 99)
    assert fields.printed_total - fields.printed_matching == 1
    wrong = [name for name, (right, total) in fields.groups.items() if right != total]
    assert wrong == ["Charge and tax rows"]


def test_a_value_where_the_bill_is_blank_is_not_a_printed_field():
    assert BY_ID["dev-01"]["bill"]["meter_rows"][0]["mdi_kw"] is None

    fields = score("dev-01", lambda bill: bill["meter_rows"][0].update(mdi_kw=7.0)).fields

    assert (fields.matching, fields.total) == (98, 99)
    assert (fields.printed_matching, fields.printed_total) == (92, 92)


def test_one_missing_list_row_is_many_wrong_fields():
    result = score("dev-01", lambda bill: bill["usage_history"].pop(0))

    # Compared by position: every later month moves up by one place.
    right, total = result.fields.groups["Usage history"]
    assert total == 26 and right < total / 2
    assert any("not in the list" in line for line in report_for(
        saved({"dev-01": expected_with_first_month_missing()}), [BY_ID["dev-01"]]).splitlines())


def expected_with_first_month_missing() -> dict:
    reading = perfect_reading(BY_ID["dev-01"])
    reading["bill"]["usage_history"].pop(0)
    return reading


# --- checks (AC9) ---


def test_a_misread_digit_on_a_clean_bill_is_a_false_alarm():
    result = score("dev-01", lambda bill: bill["meter_rows"][0].update(current_reading=99999))

    assert count_pairs([result])[OK, WARN] >= 1
    assert not result.overall_right()


def test_a_planted_error_read_as_the_correct_value_is_a_missed_error():
    # dev-09 has a wrong per-unit rate (36.46). Here the AI "reads" the official one.
    def correct_it(bill):
        row = next(r for r in bill["charge_rows"] if r["kind"] == "variable")
        row["rate"] = 33.10

    pairs = {check: (want, got) for check, want, got in score("dev-09", correct_it).check_pairs()}

    assert pairs["R1"] == (WARN, OK)


def test_a_planted_error_with_a_missing_number_counts_as_cant_check():
    def lose_the_units(bill):
        bill["meter_rows"][0]["units_kwh"] = None

    pairs = {check: (want, got)
             for check, want, got in score("dev-04", lose_the_units).check_pairs()}

    assert pairs["A1"] == (WARN, CANT_CHECK)


def test_a_wrongly_refused_bill_has_no_result_for_its_nine_checks():
    result = score("dev-04", lambda bill: bill.update(no_of_months=2))

    assert result.verdict.status == "refused"
    assert count_pairs([result]) == {(OK, NO_RESULT): 8, (WARN, NO_RESULT): 1}
    assert not result.overall_right()


def test_a_failed_case_stays_in_the_totals():
    readings = {case["id"]: perfect_reading(case) for case in DEV_CASES}
    readings["dev-04"] = None
    text = report_for(saved(readings))

    assert "| All scored fields | 1157 of 1251 |" in text  # dev-04 has 94 fields
    assert "| Missed errors: no result | 1 of 8 |" in text
    assert "| Not checked: no result | 8 of 91 |" in text
    assert "| Overall result right | 10 of 11 |" in text
    assert "no result: all 94 fields count as not matching" in text


def test_a_refusal_for_the_wrong_reason_is_not_right():
    # dev-15 covers several months. Read as one month, it gets a report instead.
    assert not score("dev-15", lambda bill: bill.update(no_of_months=1)).refusal_right()
    assert not score_case(BY_ID["dev-15"], None, TARIFFS).refusal_right()
    assert not score_case(BY_ID["dev-13"], {"document_type": "other_bill", "bill": None},
                          TARIFFS).refusal_right()


def test_an_expected_cant_check_gets_its_own_line():
    # No dev case expects it, so this golden case is changed by hand.
    case = copy.deepcopy(BY_ID["dev-01"])
    case["bill"]["no_of_months"] = None
    case["expected"]["checks"]["M2"] = CANT_CHECK
    case["expected"]["overall"] = "incomplete"
    text = report_for(saved({"dev-01": perfect_reading(case)}), [case])

    assert "| Can't check expected, and the app said so | 1 of 1 |" in text
    assert "| False alarms | 0 of 8 |" in text


def test_the_wrong_row_is_not_a_named_row():
    # dev-05: the planted error is on a Variable row. Its amount is read as
    # correct, and another row's amount is misread, so A2 warns on the wrong row.
    def move_the_error(bill):
        for row in bill["charge_rows"]:
            if row["kind"] == "variable":
                row["amount"] = round(row["units"] * row["rate"], 2)
            elif row["kind"] == "fixed":
                row["amount"] += 100

    result = score("dev-05", move_the_error)

    assert result.verdict.checks["A2"] == WARN
    assert result.row_named() is False


# --- the report (AC10, 11, 12) ---


def test_a_false_alarm_lists_its_field_differences():
    reading = perfect_reading(BY_ID["dev-01"])
    reading["bill"]["meter_rows"][0]["current_reading"] = 99999.0
    text = report_for(saved({"dev-01": reading}), [BY_ID["dev-01"]])

    problems = text.split("## False alarms and missed errors")[1].split("## All field")[0]
    assert "**dev-01 A1: false alarm.**" in problems
    assert "bill.meter_rows[0].current_reading: expected" in problems
    assert "got `99999.0`" in problems


def test_invented_values_are_listed():
    reading = perfect_reading(BY_ID["dev-01"])
    reading["bill"]["customer_type"] = "REGULAR"
    text = report_for(saved({"dev-01": reading}), [BY_ID["dev-01"]])

    assert "- dev-01 bill.customer_type: `'REGULAR'`" in text
    assert "| All scored fields | 99 of 99 |" in text


def test_calls_retries_time_and_cost():
    data = saved({"dev-01": perfect_reading(BY_ID["dev-01"])})
    attempt = data["cases"][0]["attempts"][0]
    attempt["read_by"] = "claude"
    attempt["tries"] = [
        one_try(outcome="timeout", latency_ms=20000, input_tokens=None, output_tokens=None,
                cost_usd=None),
        one_try(outcome="invalid_output", latency_ms=10000),
        one_try(provider="claude", latency_ms=5000, cost_usd=0.001),
    ]
    text = report_for(data, [BY_ID["dev-01"]])

    for line in ("| Calls | 3 |", "| Retries | 1 |", "| Bills read by | claude 1 |",
                 "| Call outcomes | invalid_output 1, ok 1, timeout 1 |",
                 "| Median time per call | 10.0 s |", "| Maximum time per call | 20.0 s |",
                 "| Total known cost | $0.006250 |", "| Tries with unknown cost | 1 |",
                 "| Known cost per bill | $0.006250 (1 bills) |"):
        assert line in text


def test_the_report_names_both_commits_and_makes_no_big_claims():
    text = report_for(saved({case["id"]: perfect_reading(case) for case in DEV_CASES}))

    assert "Read by commit: aaaaaaa (clean tree)" in text
    assert "Scored by commit: bbbbbbb" in text
    assert "%" not in text
    assert not re.search("accuracy|proven|proof", text, re.IGNORECASE)


def test_same_input_same_text_and_only_the_scoring_commit_may_differ():
    data = saved({"dev-01": perfect_reading(BY_ID["dev-01"])})

    assert report_for(data) == report_for(copy.deepcopy(data))
    assert report_for(data) != report_for(data, scored_by="ccccccc")
    assert same_numbers(report_for(data), report_for(data, scored_by="ccccccc"))
    data["cases"][0]["attempts"][0]["result"]["bill"]["bill_month"] = "Oct-26"
    assert not same_numbers(report_for(data), report_for(saved(
        {"dev-01": perfect_reading(BY_ID["dev-01"])})))


def test_an_unfinished_dev_report_says_so_and_keeps_every_case():
    text = report_for(saved({"dev-01": perfect_reading(BY_ID["dev-01"])}, status="started"))

    assert "**Incomplete: 1 of 15 read.**" in text
    assert "| All scored fields | 99 of 1251 |" in text
    assert "| dev-02 | not read |" in text


def test_the_report_text_with_misreads():
    """Four misreads, counted by hand. The perfect report cannot show a mixed-up line."""
    readings = {case["id"]: perfect_reading(case) for case in DEV_CASES}

    def variable_row(case_id):
        return next(r for r in readings[case_id]["bill"]["charge_rows"] if r["kind"] == "variable")

    variable_row("dev-01")["amount"] = 8725.0  # clean bill: A2 and A4 warn (2 false alarms)
    variable_row("dev-09")["rate"] = 33.10  # planted R1 not seen; A2 warns (1 false alarm)
    readings["dev-08"]["bill"]["lps_10_amount"] = None  # planted A5: Can't check
    readings["dev-03"]["bill"]["sanctioned_load_kw"] = None  # clean bill, R2: Can't check
    text = report_for(saved(readings))

    for line in ("| All scored fields | 1247 of 1251 |",
                 "| Errors caught | 6 of 8 |",
                 "| Missed errors: the app said OK | 1 of 8 |",
                 "| Missed errors: the app said Can't check | 1 of 8 |",
                 "| Missed errors: no result | 0 of 8 |",
                 "| False alarms | 3 of 91 |",
                 "| Not checked: the app said Can't check | 1 of 91 |",
                 "| Not checked: no result | 0 of 91 |",
                 "| Right row named | 2 of 3 |",
                 "| Overall result right | 8 of 11 |"):
        assert line in text
