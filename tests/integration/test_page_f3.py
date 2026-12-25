"""The page after F3: the correction form (AC 12, 13, 15, 16).

Most tests read the HTML the server sends. The pure helpers (number, month,
money and rate boxes) are also run for real: pytest copies their marked
block out of the page and runs it with Node. Without Node those tests skip
on a PC; in CI, NODE_TESTS_REQUIRED=1 makes a missing Node a failure, so CI
cannot be green without running them.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import BillRecord, ChargeRow, MeterRow, UsageMonth

REPO_ROOT = Path(__file__).resolve().parents[2]
F3_HEADING = "## Correction form and checks (F3, shown from 0.5.0)"
HELPERS_START = "// --- pure helpers"
HELPERS_END = "// --- end of pure helpers ---"


@pytest.fixture(scope="module")
def page() -> str:
    response = TestClient(create_app()).get("/")
    assert response.status_code == 200
    return response.text


@pytest.fixture(scope="module")
def script(page) -> str:
    return page.split("<script>", 1)[1].split("</script>", 1)[0]


def f3_legal_lines() -> list[str]:
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    section = text.split(F3_HEADING, 1)[1].split("\n## ", 1)[0]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


# --- AC15: the F3 sentences come from docs/LEGAL_TEXT.md ---


def test_legal_text_has_the_f3_sentences():
    assert f3_legal_lines() == [
        "Your corrections are sent to our server for the checks and are not saved.",
        "Rates are not compared with the official tariff yet.",
    ]


def test_page_shows_the_f3_sentences(page):
    for line in f3_legal_lines():
        assert line in page, line


# --- AC12: every extracted field can be edited ---


def field_names_in_page(script: str) -> set[str]:
    # Each box is described as ["name", "Label", "kind"].
    return set(re.findall(r'\["([a-z0-9_]+)", "[^"]+", "[a-z_]+"\]', script))


def test_every_bill_field_has_a_box_except_previous_reading_date(script):
    shown = field_names_in_page(script)
    lists = {"meter_rows", "charge_rows", "tax_rows", "usage_history"}
    expected = set(BillRecord.model_fields) - lists - {"previous_reading_date"}

    assert expected <= shown
    assert "previous_reading_date" not in shown
    for list_name in lists:
        assert f"{list_name}: {{" in script, list_name


@pytest.mark.parametrize("row_model", [MeterRow, ChargeRow, UsageMonth])
def test_every_row_field_has_a_box(script, row_model):
    assert set(row_model.model_fields) <= field_names_in_page(script)


def test_charge_and_tax_rows_can_be_added_and_removed(page):
    for list_name in ("charge_rows", "tax_rows"):
        assert f'data-add="{list_name}"' in page
    assert 'remove.dataset.role = "remove"' in page
    # Every kind the schema knows can be chosen in the "Type" select.
    for kind in ("fixed", "variable", "uqa", "fca", "phl", "electricity_duty", "sales_tax",
                 "muct", "other"):
        assert f'["{kind}", "' in page


def test_buttons_inside_the_form_never_submit_it(page):
    # Enter in a box presses the form's first submit button. Add and Remove
    # are type="button", so Enter can never remove or add a row.
    add_buttons = re.findall(r"<button[^>]*data-add=[^>]*>", page)
    assert len(add_buttons) == 4
    assert all('type="button"' in button for button in add_buttons)
    assert 'remove.type = "button"' in page


def test_usage_history_is_in_a_closed_details(page):
    assert '<details id="usage-details">' in page
    assert "usageDetails.open = false" in page


def test_month_boxes_show_the_hint(page):
    assert 'input.placeholder = "Sep-26"' in page


def test_date_boxes_use_the_date_type(page):
    assert 'input.type = kind === "date" ? "date" : "text"' in page


# --- AC16: safe, accessible, restylable ---


def test_every_box_has_a_linked_label_and_an_error_line(script):
    # Boxes are only made in buildField, which links the label and the error line.
    assert script.count('make("input")') == 1
    assert script.count('make("select")') == 1
    assert "label.htmlFor = id" in script
    assert 'input.setAttribute("aria-describedby", error.id)' in script


def test_script_never_writes_html(script):
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert risky not in script, risky


def test_script_does_not_depend_on_the_look(script):
    # The CSS can be replaced by a new design without touching the script.
    for look in ("className", "classList", ".style", "getElementsByClassName",
                 'querySelector(".', "querySelectorAll(\"."):
        assert look not in script, look


def test_hidden_stays_hidden_whatever_the_css(page):
    assert "[hidden] { display: none !important; }" in page


def test_form_fits_a_phone(page):
    # Boxes wrap in a grid instead of making the page wider than the screen.
    assert "grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr))" in page
    assert "box-sizing: border-box" in page


# --- AC13: the pure helpers, run with Node ---

CASES = {
    "parseNumber": [
        ("12,020.24", 12020.24), (" 1 234 ", 1234), ("", None), ("   ", None), ("-0.45", -0.45),
        ("+5", 5), (".5", 0.5), ("12.", 12), ("1,000,000,000", 1000000000), ("0", 0),
        ("12a", "error"), ("1e5", "error"), ("NaN", "error"), ("Infinity", "error"),
        ("-", "error"), ("1.2.3", "error"), ("1000000001", "error"),
    ],
    "parseWhole": [("1", 1), (" 2 ", 2), ("", None), ("1.5", "error"), ("-1", "error"),
                   ("one", "error")],
    "normaliseMonth": [
        ("Sep-26", "Sep-26"), ("sep-26", "Sep-26"), ("SEP-26", "Sep-26"), (" Sep-26 ", "Sep-26"),
        ("", None), ("Sept 26", "error"), ("Sep-2026", "error"), ("Abc-26", "error"),
        ("09-26", "error"),
    ],
    "boxMoney": [(12020.24, "12020.24"), (350, "350.00"), (-47.25, "-47.25"), (0, "0.00"),
                 (-0.001, "0.00"), (1234567.5, "1234567.50")],
    "boxRate": [(33.1, "33.10"), (0.5194, "0.5194"), (-0.45, "-0.45"), (350, "350.00"),
                (2.0581, "2.0581"), (10.54, "10.54"), (0.123456, "0.1235"), (-0.00001, "0.0000")],
}


def node_or_skip() -> str:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("NODE_TESTS_REQUIRED") == "1":
            pytest.fail("Node tests are required here but node is not installed", pytrace=False)
        pytest.skip("node is not installed")
    return node


@pytest.fixture(scope="module")
def helper_results(page, tmp_path_factory) -> dict:
    """Run every case through the page's own helper code in Node, once."""
    node = node_or_skip()
    # The block starts on the line after the start marker.
    block = page.split(HELPERS_START, 1)[1].split("\n", 1)[1].split(HELPERS_END, 1)[0]
    inputs = {name: [case[0] for case in cases] for name, cases in CASES.items()}
    script = (
        block
        + "\nconst inputs = " + json.dumps(inputs) + ";"
        + "\nconst helpers = { parseNumber, parseWhole, normaliseMonth, boxMoney, boxRate };"
        + "\nconst results = {};"
        + "\nfor (const name of Object.keys(inputs)) {"
        + " results[name] = inputs[name].map(function (x) { return helpers[name](x); }); }"
        + "\nconsole.log(JSON.stringify(results));"
    )
    path = tmp_path_factory.mktemp("node") / "helpers.js"
    path.write_text(script, encoding="utf-8")
    finished = subprocess.run([node, str(path)], capture_output=True, text=True, timeout=60)
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


def as_expected(result):
    """{"value": x} -> x, {"error": ...} -> "error", a plain string stays."""
    if isinstance(result, dict):
        return "error" if "error" in result else result["value"]
    return result


@pytest.mark.parametrize(
    "helper, index",
    [(name, index) for name, cases in CASES.items() for index in range(len(cases))],
    ids=[f"{name}-{case[0]!r}" for name, cases in CASES.items() for case in cases],
)
def test_page_helper(helper_results, helper, index):
    given, expected = CASES[helper][index]

    assert as_expected(helper_results[helper][index]) == expected, given


def test_error_messages_say_what_to_write(helper_results):
    assert helper_results["normaliseMonth"][5] == {"error": "Please write it like Sep-26."}
    assert helper_results["parseNumber"][10] == {"error": "Please write a number, like 12020.24."}
