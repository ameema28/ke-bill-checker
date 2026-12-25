"""The checks against golden set v1, dev cases only (F3 AC11).

Held-out cases ("ho-") are used once, in the M5 evaluation (ADR-005), so the
cases are filtered by id BEFORE anything else looks at them, and a guard
test proves that only dev cases got through.

These tests feed the golden bill values straight to the checks. No image is
read, so they say nothing about how well the AI reads a bill. The rate checks
R1 and R2 use the real tariff file (F4 AC14); the golden set was written from
the same official table, so this tests our logic, not the table.
"""
import json
from pathlib import Path

import pytest

from app.schemas import BillRecord, DocumentType
from app.services.checks import WARN, find_refusal, run_checks
from app.services.tariff import load_tariffs

GOLDEN_FILE = Path(__file__).resolve().parents[2] / "eval" / "golden_set_v1.json"
OUR_CHECKS = ("A1", "A2", "A3", "A4", "A5", "R1", "R2", "M1", "M2")
TARIFFS = load_tariffs()


def load_dev_cases() -> list[dict]:
    cases = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))["cases"]
    return [case for case in cases if case["id"].startswith("dev-")]


DEV_CASES = load_dev_cases()
REPORT_CASES = [case for case in DEV_CASES if case["expected"]["status"] == "report"]
REFUSED_CASES = [case for case in DEV_CASES if case["expected"]["status"] == "refused"]


def case_id(case):
    return case["id"]


def test_only_dev_cases_are_used():
    assert DEV_CASES, "no dev cases found"
    assert all(case["id"].startswith("dev-") for case in DEV_CASES)
    assert all(case["split"] == "dev" for case in DEV_CASES)


def as_input(case):
    bill = case["bill"]
    return (DocumentType(case["document"]["type"]),
            None if bill is None else BillRecord.model_validate(bill))


@pytest.mark.parametrize("case", REFUSED_CASES, ids=case_id)
def test_refused_cases(case):
    refusal = find_refusal(*as_input(case))

    assert refusal is not None
    assert refusal.status == case["expected"]["status"]
    assert refusal.reason == case["expected"]["reason"]


@pytest.mark.parametrize("case", REPORT_CASES, ids=case_id)
def test_report_cases_match_the_expected_checks(case):
    document_type, bill = as_input(case)
    assert find_refusal(document_type, bill) is None

    report = run_checks(bill, TARIFFS)

    got = {check.id: check.status for check in report.checks}
    expected = {check_id: case["expected"]["checks"][check_id] for check_id in OUR_CHECKS}
    assert got == expected
    # overall is compared for EVERY dev report case (dev-09, dev-10 too since F4).
    assert report.overall == case["expected"]["overall"]


@pytest.mark.parametrize(
    "case",
    [case for case in REPORT_CASES if "flagged_row_contains" in case["expected"]],
    ids=case_id,
)
def test_the_flagged_row_is_named_in_a_warning_part(case):
    text = case["expected"]["flagged_row_contains"]
    flagged = [check_id for check_id in OUR_CHECKS if case["expected"]["checks"][check_id] == WARN]
    report = run_checks(as_input(case)[1], TARIFFS)

    warn_labels = [part.label for check in report.checks if check.id in flagged
                   for part in check.parts if part.status == WARN]
    assert any(text in label for label in warn_labels), warn_labels
