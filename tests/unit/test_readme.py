"""The README is the first thing a visitor sees, so its links must work.

No network: only files in the repository are checked, not web addresses.
"""
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
PRIVACY_HEADING = "## Privacy and data policy"


def read(name: str) -> str:
    return (REPO_ROOT / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["README.md", "docs/HOW_IT_WORKS.md"])
def test_every_relative_link_and_picture_points_to_a_file(name):
    # "](target)" is the end of a link and of a picture, so one pattern finds both.
    targets = re.findall(r"\]\(([^)\s]+)\)", read(name))
    files = [t.split("#")[0] for t in targets if not t.startswith("http")]
    files = [f for f in files if f]  # "#part" alone stays on the same page
    assert files, "no relative links found: is the pattern still right?"
    folder = (REPO_ROOT / name).parent  # links are relative to the file they are in
    missing = [f for f in files if not (folder / f).is_file()]
    assert missing == []


def test_the_privacy_link_on_the_page_finds_its_heading():
    # GitHub makes "#privacy-and-data-policy" from this heading. A new heading breaks the link.
    assert PRIVACY_HEADING in read("README.md").splitlines()
    assert 'ke-bill-checker#privacy-and-data-policy"' in read("app/templates/index.html")


@pytest.mark.parametrize("placeholder", ["[TO DO]", "[VIDEO LINK]"])
def test_the_readme_holds_no_placeholder(placeholder):
    assert placeholder not in read("README.md")
