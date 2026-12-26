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
    # git may check the template out with Windows line endings (core.autocrlf);
    # the tests below match code across lines, so they see "\n" either way.
    return response.text.replace("\r\n", "\n")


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
        "We compare the per-unit rate and the fixed charge with the official tariff. Other charges and taxes are only checked as sums.",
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


# --- AC14: Check my bill and the report ---


def test_check_sends_the_corrected_bill_as_json(script):
    assert 'const CHECK_URL = "/api/v1/bills/check";' in script
    assert '"Content-Type": "application/json"' in script
    assert 'JSON.stringify({ document_type: "ke_bill", bill: bill })' in script
    # Typed by the user in a later feature; the page never builds a box for it.
    assert "bill.previous_reading_date = null;" in script


def test_a_bad_box_stops_the_check_and_gets_the_focus(script):
    assert "if (bill === null) {" in script
    assert "firstBad.focus();" in script
    # Every closed block around a bad box is opened before it gets the focus
    # (since F6 most boxes are folded away, the usage history even twice).
    assert "openAround(input);" in function_body(script, "function showError(")
    opened = function_body(script, "function openAround(")
    assert "while (block) {" in opened and "block.open = true;" in opened
    collect = function_body(script, "function collectBill(")
    assert collect.index("showError(input, result.error);") < collect.index("firstBad.focus();")


def test_a_blank_usage_month_is_an_error_but_a_blank_bill_month_is_null(script):
    assert "month.value === null ? { error: MONTH_HINT } : month" in script
    assert 'if (kind === "month") {\n        return normaliseMonth(text);' in script


def test_a_second_click_while_checking_sends_nothing(script):
    assert "if (checking) {\n        return;  // a second click while waiting sends nothing" in script
    assert "checkButton.disabled = true;" in script


def test_any_change_hides_the_old_report(script):
    assert 'const STALE = "You changed a number. Check again.";' in script
    assert 'billForm.addEventListener("input", formChanged);' in script
    assert 'billForm.addEventListener("change", formChanged);' in script


def test_a_reply_for_old_numbers_is_dropped(script):
    # formVersion goes up on every edit, add, remove (formChanged) and when a
    # new form is built (buildForm). A new read moves readGeneration instead.
    assert script.count("formVersion += 1;") == 2
    assert "await sendCheck(bill, formVersion, readGeneration);" in script
    assert "if (sentVersion !== formVersion) {" in script
    stale_check = script.index("if (sentVersion !== formVersion) {")
    assert stale_check < script.index("showReport(reply);", stale_check)


def function_body(script: str, signature: str) -> str:
    """The text of one function, from its signature to the next top-level one."""
    start = script.index(signature)
    return script[start:script.index("\n    }\n", start)]


def test_a_check_reply_for_an_earlier_bill_is_dropped_without_a_word(script):
    # Fix of 25 Dec 2026: a check still running when a new bill was read used
    # to write "You changed a number. Check again." onto the NEW form.
    assert script.count("readGeneration += 1;") == 1
    body = function_body(script, "async function sendCheck(")
    generation_check = body.index("if (sentGeneration !== readGeneration) {")
    # It comes before the STALE test, and it clears the message instead.
    assert generation_check < body.index("if (sentVersion !== formVersion) {")
    dropped = body[generation_check:body.index("}", generation_check)]
    assert 'checkMessage.textContent = "";' in dropped
    assert "STALE" not in dropped


def test_a_new_form_clears_any_old_message(script):
    body = function_body(script, "function buildForm(")
    assert 'checkMessage.textContent = "";' in body
    assert "hideReport();" in body


def test_a_read_that_builds_no_form_gives_the_previous_form_back(script):
    # Fix of 25 Dec 2026: after a failed new upload the corrected form stayed hidden.
    # Since F6 the form is a step of its own: a failed read stays in step 2, says
    # that the numbers are still there, and shows the button that leads to them.
    assert 'const PREVIOUS_FORM = "Your previous numbers are still here.";' in script
    click = script.split('readButton.addEventListener("click"', 1)[1].split("\n    });", 1)[0]
    assert "newForm = await readBill();" in click
    after = click.split("} finally {", 1)[1]  # "finally" also follows a reply that threw
    restore = after.split("if (!newForm && readings.current !== null) {", 1)[1].split("}", 1)[0]
    assert 'statusLine.textContent = (statusLine.textContent + " " + PREVIOUS_FORM).trim();' in restore
    assert "updateContinueButton();" in after
    # The read itself never touches the form or the pair in it.
    assert "buildForm(" not in click and "readings.current = " not in script
    shown = function_body(script, "function updateContinueButton(")
    assert "continueButton.hidden = reading || readings.current === null || currentStep > 2;" in shown


def test_only_a_new_form_counts_as_a_new_read(script):
    # readBill says true only through showReading, and showReading says true
    # only after building the form; every other way out says false, so errors,
    # another company's bill, "not a bill" and (since F6) an unclear photo all
    # keep the old form.
    read_returns = re.findall(r"return[^;]*;", function_body(script, "async function readBill("))
    assert set(read_returns) == {"return false;", "return showReading(reply, covered);"}
    assert len(read_returns) == 5  # no picture, no connection, platform reply, our error, a reading
    show = function_body(script, "function showReading(")
    assert re.findall(r"return[^;]*;", show) == ["return false;"] * 3 + ["return true;"]
    assert show.index("if (readings.waiting !== null) {") < show.index("showCurrentReading();")
    assert show.index("showCurrentReading();") < show.index("return true;")
    assert "buildForm(now.bill);" in function_body(script, "function showCurrentReading(")
    # The function, its only call with numbers, and the empty form of "Check another bill".
    assert script.count("buildForm(") == 3
    assert "buildForm({});" in function_body(script, "function forgetBill(")


def test_add_and_remove_count_as_changes(script):
    add_handler = script.split('querySelectorAll("[data-add]")', 1)[1].split("});\n    });", 1)[0]
    remove_handler = script.split('remove.addEventListener("click"', 1)[1].split("});", 1)[0]
    assert "formChanged();" in add_handler
    assert "formChanged();" in remove_handler


def test_server_errors_are_shown_and_the_form_is_kept(script):
    assert "checkMessage.textContent = messageForError(response.status, reply);" in script
    assert "reset()" not in script  # nothing typed is ever thrown away


def test_report_puts_warnings_first_in_words(script):
    assert "const STATUS_ORDER = { warn: 0, cant_check: 1, ok: 2 };" in script
    assert ('const STATUS_WORDS = { ok: "OK", warn: "Worth checking", '
            'cant_check: "Can\'t check" };') in script
    assert "block.dataset.status = check.status;" in script


def test_refusal_is_shown_after_the_check(script):
    assert 'if (reply.status === "refused") {' in script
    assert "We can't check this bill yet" in script


def test_focus_moves_to_the_report_heading(page, script):
    # Since F6 the result is step 4; every step's heading takes the focus.
    assert '<h2 tabindex="-1">Step 4 of 4: Your result</h2>' in page
    assert "showStep(4);" in function_body(script, "function showReport(")
    assert '.querySelector("h2").focus();' in function_body(script, "function showStep(")


def test_report_money_uses_a_fixed_locale(script):
    # en-IN would group 120000 as 1,20,000.00; a fixed locale keeps 120,000.00.
    assert 'new Intl.NumberFormat("en-US"' in script
    assert "toLocaleString" not in script


# --- AC15: wording ---


@pytest.mark.parametrize("words", ["error by k-electric", "overcharged", "proof"])
def test_page_never_blames_k_electric(page, words):
    assert words not in page.lower()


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


# Replies from Vercel itself (not our JSON) and the sentence each one gets.
PLATFORM_STATUSES = [413, 429, 504, 500]
PLATFORM_SENTENCES = [
    "The file is too large. The limit is 4 MB.",
    "Too many bills from this connection in a short time. Please wait 10 minutes and try again.",
    "Reading your bill took too long. Please try again in a few minutes.",
    "Something went wrong. Please try again.",
]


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
        + "\nresults.messageForPlatformReply = " + json.dumps(PLATFORM_STATUSES)
        + ".map(function (status) { return messageForPlatformReply(status, \"4\"); });"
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


def test_platform_replies_get_plain_sentences(helper_results):
    # 429 without our JSON comes from the Vercel firewall rule on reading bills.
    assert helper_results["messageForPlatformReply"] == PLATFORM_SENTENCES
