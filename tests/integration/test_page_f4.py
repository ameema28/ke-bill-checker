"""The page after F4: expected vs charged, the source and the wording (AC 13, 16, 17, 18).

Like test_page_f3.py: most tests read the HTML the server sends, and the pure
helpers (part lines, comparison rows, estimate, date, link) are run for real
with Node. In CI a missing Node is a failure (NODE_TESTS_REQUIRED=1).
"""
import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.integration.test_page_f3 import HELPERS_END, HELPERS_START, node_or_skip

REPO_ROOT = Path(__file__).resolve().parents[2]
F4_HEADING = "## Report page (F4, shown from 0.6.0)"
OLD_SENTENCE = "Rates are not compared with the official tariff yet."
NEW_SENTENCE = ("We compare the per-unit rate and the fixed charge with the official tariff. "
                "Other charges and taxes are only checked as sums.")
NO_COMPARISON = "We could not work out the difference in rupees because a number or a row is missing."


@pytest.fixture(scope="module")
def page() -> str:
    response = TestClient(create_app()).get("/")
    assert response.status_code == 200
    return response.text.replace("\r\n", "\n")


@pytest.fixture(scope="module")
def script(page) -> str:
    return page.split("<script>", 1)[1].split("</script>", 1)[0]


def function_body(script: str, signature: str) -> str:
    start = script.index(signature)
    return script[start:script.index("\n    }\n", start)]


def f4_legal_lines() -> list[str]:
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    section = text.split(F4_HEADING, 1)[1].split("\n## ", 1)[0]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


# --- AC16: the F4 text of docs/LEGAL_TEXT.md, under every report ---


def test_legal_text_has_the_f4_lines():
    assert f4_legal_lines() == [
        "This report checks the arithmetic on your bill and compares the per-unit rate and the "
        "fixed charge with the official tariff we have loaded.",
        "It is information only, not financial or legal advice, and it can be wrong (for example "
        "if a number was misread).",
        "For an official answer, contact K-Electric (118) or NEPRA.",
    ]


def test_the_report_note_holds_the_f4_lines_and_starts_hidden(page):
    note = page.split('<div class="notice" id="report-note" hidden>', 1)[1].split("</div>", 1)[0]
    for line in f4_legal_lines():
        assert f"<p>{line}</p>" in note, line


def test_the_note_is_shown_with_a_report_but_not_with_a_refusal(script):
    show = function_body(script, "function showReport(")
    refused, report = show.split("} else {", 1)
    assert "reportNote.hidden = false;" not in refused
    assert "reportNote.hidden = false;" in report
    assert "reportNote.hidden = true;" in function_body(script, "function hideReport(")


def test_the_page_states_the_sentences_from_legal_text(page):
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    assert NO_COMPARISON in text and NO_COMPARISON in page
    assert "We use the word Protected as printed on the bill." in text


# --- AC17: the old sentence is gone everywhere it was shown ---


@pytest.mark.parametrize("where", ["page", "docs/LEGAL_TEXT.md", "README.md"])
def test_the_new_sentence_replaces_the_old_one(page, where):
    if where == "page":
        text = page
    else:
        text = (REPO_ROOT / where).read_text(encoding="utf-8")
        # LEGAL_TEXT keeps the old sentence once, quoted as history.
        text = text.replace(f'it said "{OLD_SENTENCE}" before', "")
    assert OLD_SENTENCE not in text
    assert NEW_SENTENCE in text


# --- AC16: comparison, estimate and source on the page ---


def test_the_comparison_and_source_appear_only_when_a_tariff_was_used(script):
    show = function_body(script, "function showReport(")
    assert "if (reply.tariff) {\n          report.append(totalsBlock(reply.comparison));" in show
    assert "if (reply.tariff) {\n          report.append(sourceBlock(reply.tariff));" in show
    # The three total lines come before the checks, the source after them, not folded.
    assert show.index("totalsBlock(") < show.index("sortedChecks(") < show.index("sourceBlock(")
    # Since F6 the table is in the closed block with all checks.
    everything = function_body(script, "function allChecksBlock(")
    assert "if (reply.tariff) {\n        block.append(comparisonBlock(reply.comparison));" in everything
    assert everything.index("comparisonBlock(") < everything.index("sortedChecks(")


def test_a_missing_comparison_says_so(script):
    block = function_body(script, "function comparisonBlock(")
    assert 'if (!comparison) {\n        block.append(make("p", NO_COMPARISON));' in block
    # And at the top of the result, where it is not folded away.
    totals = function_body(script, "function totalsBlock(")
    assert 'if (!comparison) {\n        block.append(make("p", NO_COMPARISON));' in totals
    assert f'const NO_COMPARISON = "{NO_COMPARISON}";' in script


def test_the_table_has_the_three_columns(script):
    block = function_body(script, "function comparisonBlock(")
    assert '["", "Charged", "Official", "Difference"]' in block
    assert 'cell.scope = "col";' in block and 'what.scope = "row";' in block
    # Since F6 the estimate stands with the three lines at the top, once.
    totals = function_body(script, "function totalsBlock(")
    assert "if (comparison.tax_estimate !== null) {" in totals
    assert script.count("estimateLine(comparison.tax_estimate)") == 1


def test_the_source_link_is_made_safely(script):
    block = function_body(script, "function sourceBlock(")
    assert script.count('make("a"') == 1  # the only link the script makes
    assert "const address = safeLink(tariff.source_url);" in block
    assert "link.href = address;" in block
    assert 'link.rel = "noopener noreferrer";' in block
    assert 'make("p", "Rules as of " + formatDay(tariff.rules_as_of))' in block
    # No other way of setting an address.
    assert "setAttribute(\"href\"" not in script and ".href = tariff" not in script


def test_the_table_scrolls_inside_its_box_on_a_phone(page):
    # AC18: no sideways scroll of the page at 375 px.
    assert '[data-role="table-scroll"] { overflow-x: auto; max-width: 100%; }' in page
    assert 'scroll.dataset.role = "table-scroll";' in page
    assert "#report a { overflow-wrap: anywhere; }" in page


# --- AC13: wording ---


@pytest.mark.parametrize("words", ["error by k-electric", "overcharged", "undercharged", "refund",
                                   "proof"])
def test_page_never_blames_or_promises(page, words):
    assert words not in page.lower()


# --- the pure helpers, run with Node ---

R1_RATE = {"label": "Variable Upto 300 Units: rate", "status": "warn", "printed": 36.46,
           "expected": 33.1, "difference": 3.36}
R1_UNITS = {"label": "Variable Upto 300 Units: units", "status": "ok", "printed": 250,
            "expected": 250, "difference": 0}
R2_KW = {"label": "Fixed Charges: kW = sanctioned load", "status": "ok", "printed": 1,
         "expected": 1, "difference": 0}
R1_SMALL = {"label": "Variable row 1: rate", "status": "warn", "printed": 0.5194,
            "expected": 0.5, "difference": 0.0194}
A2_PART = {"label": "Variable Upto 300 Units", "status": "warn", "printed": 8775,
           "expected": 8275, "difference": 500}
R1_MISSING = {"label": "Official line 2: no matching variable row on the bill",
              "status": "cant_check", "printed": None, "expected": 13.01, "difference": None}
COMPARISON = {
    "fixed": {"charged": 350.0, "expected": 350.0, "difference": 0.0},
    "variable": {"charged": 1054.0, "expected": 1834.6, "difference": -780.6},
    "total": {"charged": 12404.0, "expected": 13184.6, "difference": -780.6},
    "tax_estimate": -152.22,
}

EXPRESSIONS = {
    "r1_rate": f"partLine('R1', {json.dumps(R1_RATE)})",
    "r1_units": f"partLine('R1', {json.dumps(R1_UNITS)})",
    "r2_kw": f"partLine('R2', {json.dumps(R2_KW)})",
    "r1_small": f"partLine('R1', {json.dumps(R1_SMALL)})",
    "a2": f"partLine('A2', {json.dumps(A2_PART)})",
    "r1_missing": f"partLine('R1', {json.dumps(R1_MISSING)})",
    "rows": f"comparisonRows({json.dumps(COMPARISON)})",
    "estimate": "estimateLine(163.8)",
    "estimate_negative": "estimateLine(-19.5)",
    "day": "formatDay('2026-12-25')",
    "day_odd": "formatDay('25 Dec')",
    "links": ("['https://nepra.org.pk/a%20b.pdf', 'http://nepra.org.pk/a.pdf', "
              "'javascript:alert(1)', 'nepra.org.pk/a.pdf', '', 'https://'].map(safeLink)"),
}


@pytest.fixture(scope="module")
def helpers(page, tmp_path_factory) -> dict:
    node = node_or_skip()
    block = page.split(HELPERS_START, 1)[1].split("\n", 1)[1].split(HELPERS_END, 1)[0]
    entries = ", ".join(f"{json.dumps(name)}: {expression}"
                        for name, expression in EXPRESSIONS.items())
    script = block + "\nconsole.log(JSON.stringify({" + entries + "}));"
    path = tmp_path_factory.mktemp("node_f4") / "f4_helpers.js"
    path.write_text(script, encoding="utf-8")
    finished = subprocess.run([node, str(path)], capture_output=True, text=True, timeout=60)
    assert finished.returncode == 0, finished.stderr
    return json.loads(finished.stdout)


def test_r1_lines_say_official_with_two_to_four_decimals(helpers):
    assert helpers["r1_rate"] == ("Variable Upto 300 Units: rate: Worth checking. On the bill 36.46;"
                                  " official 33.10; difference 3.36.")
    assert helpers["r1_small"] == ("Variable row 1: rate: Worth checking. On the bill 0.5194;"
                                   " official 0.50; difference 0.0194.")


def test_r1_units_and_r2_kw_are_counts(helpers):
    assert helpers["r1_units"] == ("Variable Upto 300 Units: units: OK. On the bill 250;"
                                   " official 250; difference 0.")
    assert helpers["r2_kw"] == ("Fixed Charges: kW = sanctioned load: OK. On the bill 1;"
                                " sanctioned load 1; difference 0.")


def test_a_line_without_a_bill_number_starts_with_official(helpers):
    assert helpers["r1_missing"] == ("Official line 2: no matching variable row on the bill:"
                                     " Can't check. Official 13.01.")


def test_arithmetic_lines_still_say_our_sum(helpers):
    assert helpers["a2"] == ("Variable Upto 300 Units: Worth checking. On the bill 8,775.00;"
                             " our sum 8,275.00; difference 500.00.")


def test_comparison_rows_keep_the_minus_sign_and_no_word(helpers):
    assert helpers["rows"] == [
        ["Fixed charges", "350.00", "350.00", "0.00"],
        ["Variable charges", "1,054.00", "1,834.60", "-780.60"],
        ["Total of the two", "12,404.00", "13,184.60", "-780.60"],
    ]


def test_the_estimate_line_always_says_estimate(helpers):
    assert helpers["estimate"] == ("Estimate: the taxes on this difference come to about Rs 163.80"
                                   " (worked out with the share of taxes on your bill).")
    assert helpers["estimate_negative"].startswith("Estimate: ")
    assert "about Rs -19.50 " in helpers["estimate_negative"]


def test_rules_as_of_is_a_plain_date(helpers):
    assert helpers["day"] == "25 Dec 2026"
    assert helpers["day_odd"] == "25 Dec"


def test_only_https_becomes_a_link(helpers):
    assert helpers["links"] == ["https://nepra.org.pk/a%20b.pdf", None, None, None, None, None]
