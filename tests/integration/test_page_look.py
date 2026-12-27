"""The new look (ADR-024, version 0.9.0): only CSS, a header, a bar and wrapper boxes.

These tests read the page's HTML and CSS. What only a browser can show (columns,
overlaps, the place of a black box in the sent picture) was measured in headless
Chrome; docs/DEPLOY.md lists the live checks.

L numbers refer to docs/REQUIREMENTS.md, section "The new look".
"""
import hashlib
import re

import pytest

from tests.integration.test_page_f6 import REPO_ROOT, html, page, section  # noqa: F401 (html, page: fixtures)

TEMPLATE = REPO_ROOT / "app" / "templates" / "index.html"
# Everything between <script> and </script>, with "\n" as line ending. If you change
# the script ON PURPOSE, put the new value here; a change of the look never needs that.
SCRIPT_SHA256 = "64de93e04f2a5701b936bec9176b277d8848cb1661195a76663fb20a904b56c9"
WIDE = "@media (min-width: 60rem) {"


@pytest.fixture(scope="module")
def style(page) -> str:  # noqa: F811
    """The CSS without its comments."""
    css = page.split("<style>", 1)[1].split("</style>", 1)[0]
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def rules(css: str) -> list[tuple[str, str]]:
    """Every rule as (selector, declarations), also those inside @media.

    Example: "a { color: red; }" -> [("a", "color: red;")]
    """
    return [(" ".join(selector.split()), body.strip())
            for selector, body in re.findall(r"([^{};]+)\{([^{}]*)\}", css)]


def only_rule(css: str, selector: str) -> str:
    found = [body for name, body in rules(css) if name == selector]
    assert len(found) == 1, (selector, found)
    return found[0]


def colour(style: str, name: str) -> str:
    return re.search(rf"--{name}: (#[0-9a-f]{{3,6}});", style)[1]


def contrast(one: str, other: str) -> float:
    """Contrast of two colours as in WCAG 2: contrast("#fff", "#000") -> 21.0"""
    def light(code: str) -> float:
        code = code.lstrip("#")
        code = "".join(c * 2 for c in code) if len(code) == 3 else code
        parts = [int(code[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        parts = [p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    dark, bright = sorted((light(one), light(other)))
    return (bright + 0.05) / (dark + 0.05)


# --- the script is not touched ---


def test_the_look_did_not_change_the_script():
    # The file, not the served page: Jinja fills in the upload limit there.
    # Windows may store "\r\n", so the line endings are made equal first.
    text = TEMPLATE.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert text.count("<script>") == text.count("</script>") == 1
    script = text.split("<script>", 1)[1].split("</script>", 1)[0]
    assert hashlib.sha256(script.encode("utf-8")).hexdigest() == SCRIPT_SHA256


# --- L2: header and progress bar ---


def test_the_bar_has_four_items_and_is_only_decoration(html):  # noqa: F811
    header = html.split('<header class="top">', 1)[1].split("</header>", 1)[0]
    assert "<h1>KE Bill Checker</h1>" in header
    assert ('<p class="banner">Unofficial — not affiliated with K-Electric. '
            'Information only, not financial or legal advice.</p>') in header
    bar = header.split('<ol class="progress" aria-hidden="true">', 1)[1].split("</ol>", 1)[0]
    assert re.findall(r"<li>([^<]+)</li>", bar) == [
        "Add your bill", "Cover details", "Confirm numbers", "Your result"]


def test_each_step_marks_its_own_item_and_ticks_the_ones_before(style):
    marked, ticked = {}, {}
    for selector, body in rules(style):
        for part in selector.split(", "):
            current = re.fullmatch(r"body:has\(#step-(\d):not\(\[hidden\]\)\) \.progress li:nth-child\((\d)\)", part)
            before = re.fullmatch(
                r"body:has\(#step-(\d):not\(\[hidden\]\)\) \.progress li:nth-child\(-n\+(\d)\)::before", part)
            if current:
                assert "--disc: #fff;" in body and current[1] not in marked
                marked[current[1]] = current[2]
            elif before:
                assert body == r'content: "\2713";' and before[1] not in ticked
                ticked[before[1]] = before[2]
            else:
                assert "body:has(" not in part, part
    assert marked == {"1": "1", "2": "2", "3": "3", "4": "4"}
    assert ticked == {"2": "1", "3": "2", "4": "3"}  # step 1 has none before it


# --- L3: the canvas is exactly the picture ---


def test_no_rule_gives_the_canvas_a_border_or_padding(style):
    # The script takes the canvas's rectangle for the picture. With 10 px of
    # padding every black box would land beside the detail it should cover.
    canvas_rules = [(name, body) for name, body in rules(style) if "canvas" in name]
    assert len(canvas_rules) >= 3  # the phone, "Draw a box" is on, the laptop
    for name, body in canvas_rules:
        assert "border" not in body and "padding" not in body, name


def test_the_photo_stands_beside_the_tools_only_for_a_photo(style):
    wide = style.split(WIDE, 1)[1]
    shown = "#step-2:has(#photo-tools:not([hidden]))"
    assert "display: grid" in only_rule(wide, shown)
    assert "grid-column: 1;" in only_rule(wide, f"{shown} #cover-canvas")
    # Only behind the same condition: without :has() a sticky photo would slide over the buttons.
    for name, body in rules(style):
        if "canvas" in name and "sticky" in body:
            assert name.startswith(shown)


# --- L4: the colours of the result ---


@pytest.mark.parametrize("status, name, code", [
    ("ok", "good", "#1f6b2e"), ("worth_checking", "look", "#a34700"), (None, "unsure", "#55505f")],
    ids=["ok-green", "worth_checking-orange", "incomplete-grey"])
def test_the_result_box_has_the_colour_of_its_status(style, status, name, code):
    box = '[data-role="verdict"]'
    selector = f'#report[data-status="{status}"] {box}' if status else f"#report {box}"
    body = only_rule(style.split(WIDE, 1)[0], selector)
    assert f"background: var(--{name});" in body
    assert colour(style, name) == code
    assert contrast("#fff", code) >= 4.5


def test_a_refusal_keeps_its_light_orange_box(style):
    assert "background: #fdf4ea;" in only_rule(style, '#report[data-status="refused"]')


@pytest.mark.parametrize("text, ground", [
    ("on-accent", "accent"), ("on-accent", "accent-deep"), ("quiet", "card"), ("quiet", "accent-soft"),
    ("text", "card"), ("accent", "card")])
def test_text_is_easy_to_read_on_its_ground(style, text, ground):
    assert contrast(colour(style, text), colour(style, ground)) >= 4.5


# --- L1, L5, L6 ---


def test_nothing_is_wider_than_a_small_phone(style):
    # 320 px is the smallest screen. Wider sizes are allowed only as a maximum or on a laptop.
    for name, body in rules(style.split(WIDE, 1)[0]):
        for size, unit in re.findall(r"(?<![\w-])(?:min-)?width: ([\d.]+)(px|rem)", body):
            assert float(size) * (16 if unit == "rem" else 1) <= 320, (name, body)


def test_the_first_heading_goes_away_when_the_message_is_there(style):
    assert only_rule(style, "#ask-ke:has(#draft:not([hidden])) > h3") == "display: none;"


def test_the_focus_can_be_seen_everywhere(style):
    [names] = [name for name, body in rules(style) if name.startswith("button:focus-visible")]
    for element in ("button", "input", "select", "textarea", "summary", "canvas"):
        assert f"{element}:focus-visible" in names
    # The photo's box cuts off the ring of the button inside it, so the box shows one.
    assert "outline: 3px solid" in only_rule(style, "#photo-box:has(:focus-visible)")
    # Only a heading that got the focus from the script may go without a ring.
    assert [name for name, body in rules(style) if "outline: none" in body] == ["h2:focus"]


# --- L8: the two sentences ---


def legal_lines(heading: str) -> list[str]:
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    part = text.split(heading, 1)[1].split("\n## ", 1)[0]
    return [line[2:] for line in part.splitlines() if line.startswith("- ")]


def test_the_laptop_hint_is_the_legal_line_and_only_shown_with_a_mouse(html, style):  # noqa: F811
    [hint] = legal_lines("## The new look (shown from 0.9.0)")
    assert hint.startswith("To take a photo, open this page on your phone.")
    assert f'<p class="quiet" id="laptop-hint">{hint}</p>' in section(html, 1)
    # One rule, and it hides: "not all and" is also understood by older browsers.
    assert style.count("#laptop-hint") == 1
    assert ("@media not all and (hover: hover) and (pointer: fine) { #laptop-hint { display: none; } }"
            in " ".join(style.split()))


def test_the_14_days_stand_after_the_three_lines_about_k_electric(html):  # noqa: F811
    [limit] = [line for line in legal_lines("## The message to K-Electric (F5") if "14 days" in line]
    assert limit == "Don't wait: the back of the bill (line 5) names a limit of 14 days for corrections."
    block = html.split('<section id="where-to-send" hidden>', 1)[1].split("</section>", 1)[0]
    before, after = block.split(f"<p>{limit}</p>")
    assert before.count("<li>") == 3 and "NEPRA" not in before and "NEPRA" in after


# --- L9: the example drawing ---


def test_the_sums_in_the_example_are_right(html):  # noqa: F811
    drawing = html.split("<summary>See an example</summary>", 1)[1].split("<svg", 1)[1].split("</svg>", 1)[0]

    def amount(label: str) -> float:
        """The last number in the row: amount("Sales tax") -> 100.0"""
        [row] = [line for line in drawing.splitlines() if f">{label}</text>" in line and 'x="209"' in line]
        return float(re.findall(r">([\d,.]+)</text>", row)[-1].replace(",", ""))

    fixed, variable = amount("Fixed charges"), amount("Variable charges")
    assert (fixed, variable) == (1 * 100.00, 100 * 10.00)
    electricity, taxes = amount("Electricity charges"), amount("Taxes and duties")
    assert electricity == fixed + variable == 1100
    assert taxes == amount("Electricity duty") + amount("Sales tax") == 110
    month, payable = amount("Charges for the month"), amount("Payable by due date")
    assert month == electricity + taxes and payable == month + amount("Previous dues") == 1210
    assert (amount("Late payment 5%"), amount("Late payment 10%")) == (55, 110)  # of 1,100.00
    assert (amount("Payable with 5%"), amount("Payable with 10%")) == (payable + 55, payable + 110)
    # The boxes in the middle say the same as the calculation.
    assert ">Rs 1,210</text>" in drawing and ">100 units</text>" in drawing


def test_the_example_is_at_most_36rem_wide_and_fits_on_a_laptop_screen(style):
    everywhere, wide = style.split(WIDE, 1)
    assert "max-width: 36rem;" in only_rule(everywhere, "figure svg")
    assert only_rule(wide, "figure svg") == "max-width: min(36rem, 62vh);"


# --- L7: clean CSS ---


def test_every_class_is_used_in_the_page_and_in_the_css(html, style):  # noqa: F811
    in_html = {name for names in re.findall(r'class="([^"]+)"', html) for name in names.split()}
    in_css = {name for selector, _ in rules(style) for name in re.findall(r"\.([a-z][\w-]*)", selector)}
    assert in_html == in_css


def test_every_colour_name_is_used(style):
    names = set(re.findall(r"(--[a-z-]+):", style))
    assert names == set(re.findall(r"var\((--[a-z-]+)\)", style))
