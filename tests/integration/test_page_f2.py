"""The page after F2: privacy text, the form, waiting and result texts, safe DOM use.

The page's script runs only in a browser, so these tests read the HTML the
server sends. AC13 in docs/REQUIREMENTS.md, section F2.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
F2_HEADING = "## Privacy note, F2 extraction (shown now)"


@pytest.fixture(scope="module")
def page() -> str:
    response = TestClient(create_app()).get("/")
    assert response.status_code == 200
    return response.text


def f2_privacy_lines() -> list[str]:
    """The F2 privacy note from docs/LEGAL_TEXT.md, one sentence group per line.

    Example: "- So please black out ..." -> "So please black out ..."
    """
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    section = text.split(F2_HEADING, 1)[1].split("\n## ", 1)[0]
    lines = []
    for line in section.splitlines():
        if line.startswith("- "):
            lines.append(line[2:])
        elif line.startswith("**") and line.endswith("**"):
            lines.append(line.strip("*"))
    return lines


def test_legal_text_still_has_the_f2_section():
    # Guards the test below: if the heading changed, it would check nothing.
    lines = f2_privacy_lines()

    assert lines[0] == "What happens to your bill"
    assert len(lines) == 7


def test_page_no_longer_shows_the_old_heading(page):
    assert "Your bill stays private." not in page


def test_page_shows_the_f2_privacy_text_exactly(page):
    for line in f2_privacy_lines():
        assert line in page, line


def test_page_no_longer_shows_the_test_version_text(page):
    assert "not sent to any AI service" not in page
    assert "Test version" not in page


def test_page_links_to_the_readme_for_the_data_policies(page):
    # The privacy text says "(link in the README)", so the README must be reachable.
    assert "github.com/ameema28/ke-bill-checker#privacy-and-data-policy" in page


def test_form_sends_the_bill_to_extract(page):
    assert 'action="/api/v1/bills/extract"' in page
    assert ">Read my bill</button>" in page


def test_page_has_the_waiting_and_result_texts(page):
    assert "Reading your bill... this can take up to a minute." in page
    assert "Read by AI. Please compare these numbers with your bill." in page
    assert "Not found on the bill" in page
    # The button is disabled while waiting, so a double click costs one call.
    assert "button.disabled = true" in page


def test_page_explains_the_dash(page):
    assert "A dash (–) means no value was found there." in page
    assert 'const DASH = "–";' in page


def test_blank_meter_mdi_shows_a_dash(page):
    # Meter columns: register, previous, current, units, MDI. Only MDI gets the dash.
    assert '["text", "text", "text", "text", "dash"]' in page


def test_charges_and_taxes_format_only_the_amount_as_money(page):
    # Columns: label, units, rate, amount. Rates such as 0.5194 must stay as
    # printed, so the Rate column is "dash", never "money".
    assert page.count('["text", "dash", "dash", "money"]') == 2


def test_totals_and_subtotals_are_money(page):
    assert 'fieldTable("Totals (Rs)", "money",' in page
    assert 'fieldTable("Bill details", "text",' in page
    assert 'addCell(tableRow, "td", totalRow[1], "money")' in page


def test_money_format_does_not_depend_on_the_browser_locale(page):
    # en-IN would group 120000 as 1,20,000.00; a fixed locale keeps 120,000.00.
    assert 'new Intl.NumberFormat("en-US"' in page
    assert "minimumFractionDigits: 2" in page
    assert "maximumFractionDigits: 2" in page
    # -0 and -0.001 show as 0.00, not -0.00.
    assert 'signDisplay: "negative"' in page
    assert "toLocaleString" not in page


def test_a_missing_amount_is_never_shown_as_zero(page):
    # The missing check runs before formatMoney, so null never reaches it.
    missing_check = page.index("if (missing) {")
    money_call = page.index("formatMoney(value) : String(value)")
    assert missing_check < money_call


@pytest.mark.parametrize(
    "words",
    ["another company's bill", "doesn't look like an electricity bill",
     "took too long", "The file is too large."],
    ids=["other_bill", "not_a_bill", "vercel-504", "vercel-413"],
)
def test_page_has_a_message_for_each_case_the_server_cannot_word(words, page):
    assert words in page


def test_page_never_writes_html_from_strings(page):
    # Values are added only with createElement + textContent.
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert risky not in page, risky
    assert "textContent" in page
    assert "createElement" in page


def test_page_fits_a_phone(page):
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in page
    # Wide tables scroll inside their own box instead of widening the page.
    assert "overflow-x: auto" in page
