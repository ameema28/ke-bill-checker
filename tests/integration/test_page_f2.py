"""The page after F2: privacy text, the upload form, waiting texts, safe DOM use.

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
    # Since F6 the script sends it (a covered picture, or a PDF after the
    # tick); no form in the page has an address of its own.
    assert 'const EXTRACT_URL = "/api/v1/bills/extract";' in page
    assert 'fetch(EXTRACT_URL, { method: "POST", body: body })' in page
    assert page.count("fetch(EXTRACT_URL") == 1
    assert "action=" not in page
    assert ">Read my bill</button>" in page


def test_page_has_the_waiting_and_result_texts(page):
    assert "Reading your bill... this can take up to a minute." in page
    assert "Read by AI. Please compare these numbers with your bill." in page
    # The button is disabled while waiting, so a double click costs one call.
    assert "readButton.disabled = true" in page


# The read-only result tables (dash, money columns) were replaced by the F3
# correction form in 0.5.0; their tests moved to test_page_f3.py.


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
