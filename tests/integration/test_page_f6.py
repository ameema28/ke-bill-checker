"""The page in 4 steps (F6, ADR-022): covering, the tick, the unclear photo.

Like test_page_f3.py: some tests read the HTML the server sends, and the pure
helpers are run for real with Node (in CI a missing Node is a failure). What
only a browser can do (canvas, camera, the request that is really sent) is
tested by hand in headless Chrome; docs/DEPLOY.md lists the live checks.

AC numbers refer to docs/REQUIREMENTS.md, section F6.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.fakes import golden_case
from tests.integration.test_page_f3 import (
    HELPERS_END,
    HELPERS_START,
    function_body,
    node_or_skip,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
F6_HEADING = "## The page in 4 steps (F6, shown from 0.7.0)"


@pytest.fixture(scope="module")
def page() -> str:
    response = TestClient(create_app()).get("/")
    assert response.status_code == 200
    return response.text.replace("\r\n", "\n")


@pytest.fixture(scope="module")
def script(page) -> str:
    return page.split("<script>", 1)[1].split("</script>", 1)[0]


@pytest.fixture(scope="module")
def html(page) -> str:
    """The page without its script and its style."""
    return page.split("</style>", 1)[1].split("<script>", 1)[0]


@pytest.fixture(scope="module")
def run_helpers(page, tmp_path_factory):
    """run_helpers(js) runs the page's own pure helpers in Node, then js.

    js is the body of a function; what it returns comes back as Python data.
    Example: run_helpers("return fitSize(4000, 3000, 2600);") -> {"width": 2600, "height": 1950}
    """
    node = node_or_skip()
    block = page.split(HELPERS_START, 1)[1].split("\n", 1)[1].split(HELPERS_END, 1)[0]
    path = tmp_path_factory.mktemp("node_f6") / "f6_helpers.js"

    def run(js: str):
        path.write_text(block + "\nconst answer = (function () {" + js + "})();"
                        "\nconsole.log(JSON.stringify(answer === undefined ? null : answer));",
                        encoding="utf-8")
        finished = subprocess.run([node, str(path)], capture_output=True, text=True,
                                  encoding="utf-8", timeout=60)
        assert finished.returncode == 0, finished.stderr
        return json.loads(finished.stdout)

    return run


def section(html: str, step: int) -> str:
    return html.split(f'<section id="step-{step}"', 1)[1].split("\n  </section>", 1)[0]


def f6_legal_lines() -> list[str]:
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    part = text.split(F6_HEADING, 1)[1].split("\n## ", 1)[0]
    return [line[2:] for line in part.splitlines() if line.startswith("- ")]


PROMISE, TICK_TEXT, NOT_COVERED, PDF_TEXT, NO_SCRIPT = f6_legal_lines()[:5]


# --- A1, A2, A10: step 1 ---


def test_step_1_has_the_two_buttons_and_three_tips(html):
    step = section(html, 1)
    assert ">Take a photo</button>" in step and ">Choose a file</button>" in step
    assert '<input type="file" id="camera-input" accept="image/*" capture="environment" hidden>' in step
    assert '<input type="file" id="file-input" accept=".jpg,.jpeg,.png,.pdf" hidden>' in step
    tips = step.split("<h3>For a good photo</h3>", 1)[1].split("</ul>", 1)[0]
    assert tips.count("<li>") == 3


def test_the_camera_button_is_hidden_on_a_device_with_a_mouse(page):
    assert ("@media (hover: hover) and (pointer: fine) { #camera-button { display: none; } }"
            in page)


def test_the_promise_stands_above_the_buttons_and_is_never_folded(html):
    step = section(html, 1)
    assert step.index(PROMISE) < step.index('id="start-buttons"')
    assert "<details" not in step[:step.index(PROMISE)]


def test_the_example_is_closed_and_says_it_is_made_up(html):
    example = html.split("<summary>See an example</summary>", 1)[1].split("</details>", 1)[0]
    assert "<details>\n      <summary>See an example</summary>" in html  # no "open"
    drawing = example.split("<svg", 1)[1].split("</svg>", 1)[0]
    assert ">Made-up example</text>" in drawing  # inside the picture too
    assert "Made-up example." in example.split("<figcaption>", 1)[1]
    assert drawing.count('fill="#000"') == 5  # the covered details
    assert "K-Electric" not in example and "http" not in drawing


def test_the_f2_privacy_note_is_in_a_closed_block(html):
    block = html.split('<details id="privacy">', 1)[1].split("</details>", 1)[0]
    assert "<summary>What happens to your bill</summary>" in block
    assert block.count("<li>") == 6


# --- A8: without JavaScript nothing can be sent ---


def test_without_javascript_nothing_can_be_sent(html, script):
    assert f"<noscript><p class=\"notice\">{NO_SCRIPT}</p></noscript>" in html
    assert '<div id="start-buttons" hidden>' in html
    assert all(f'<section id="step-{step}" hidden>' in html for step in (2, 3))
    # Shown by the very last line, so a script that fails shows no button either.
    assert script.rstrip().endswith("startButtons.hidden = false;")
    # The only form is the one with the numbers; it has no address and no file.
    forms = re.findall(r"<form[^>]*>", html)
    assert forms == ['<form id="bill-form" novalidate>']
    assert 'type="file"' not in html.split("<form", 1)[1]


# --- the legal lines ---


def test_legal_text_has_the_f6_lines():
    assert len(f6_legal_lines()) == 8
    assert PROMISE.startswith("Cover your personal details first.")


@pytest.mark.parametrize("line", [PROMISE, TICK_TEXT, NOT_COVERED, PDF_TEXT, NO_SCRIPT])
def test_the_page_shows_the_legal_lines_of_steps_1_and_2(html, line):
    assert line in html


# --- A3, A4: covering ---


def test_step_2_has_the_tools_and_both_lists(html):
    step = section(html, 2)
    for button in ("Undo last box", "Remove all boxes", "Choose another photo", "Add a box"):
        assert f">{button}</button>" in step, button
    cover, leave = step.split("<h3>Cover these</h3>", 1)[1].split("<h3>Leave these visible</h3>")
    for words in ("Name and address", "CNIC number", "Account, contract and consumer numbers",
                  "Invoice number and dispatch ID", "Meter number", "QR codes"):
        assert f"<li>{words}</li>" in cover, words
    for words in ("Bill month", "Tariff and load", "Meter readings", "Units, charges and totals",
                  "Dates"):
        assert f"<li>{words}</li>" in leave, words


def test_the_photo_is_turned_upright_and_never_fills_the_screen(page, script):
    assert 'createImageBitmap(file, { imageOrientation: "from-image" })' in script
    canvas_style = page.split("#cover-canvas {", 1)[1].split("}", 1)[0]
    assert "max-height: 70vh" in canvas_style
    # A border would move the picture away from the canvas's rectangle.
    assert "border" not in canvas_style and "padding" not in canvas_style
    assert "This picture can't be opened here. Please use a JPEG or PNG photo." in script


def test_fit_size_shrinks_and_never_enlarges(run_helpers):
    assert run_helpers("return [fitSize(4000, 3000, 2600), fitSize(3000, 4000, 2600),"
                       " fitSize(700, 900, 2600), fitSize(5200, 1, 2600)];") == [
        {"width": 2600, "height": 1950}, {"width": 1950, "height": 2600},
        {"width": 700, "height": 900}, {"width": 2600, "height": 1}]


def test_screen_places_become_picture_places(run_helpers):
    # Shown 300 x 400 at (10, 50); the real picture is ten times larger.
    shown = "const shown = {left: 10, top: 50, width: 300, height: 400}, picture = {width: 3000, height: 4000};"
    assert run_helpers(shown + "return [toPicturePoint(160, 250, shown, picture),"
                       " toPicturePoint(0, 0, shown, picture), toPicturePoint(999, 999, shown, picture)];") == [
        {"x": 1500, "y": 2000}, {"x": 0, "y": 0}, {"x": 3000, "y": 4000}]


def test_a_box_can_be_dragged_in_any_direction_and_covers_whole_pixels(run_helpers):
    same = {"x": 10, "y": 20, "width": 41, "height": 21}
    results = run_helpers("""
        const picture = {width: 1000, height: 1000};
        const a = {x: 10.6, y: 20.2}, b = {x: 50.1, y: 40.9};
        return [boxBetween(a, b, picture), boxBetween(b, a, picture),
                boxBetween({x: a.x, y: b.y}, {x: b.x, y: a.y}, picture),
                boxBetween(a, a, picture), boxBetween(a, {x: 500, y: a.y}, picture)];""")
    assert results == [same, same, same, None, None]  # a tap or a flat line is no box


def test_keys_move_and_resize_the_box_but_never_out_of_the_picture(run_helpers):
    results = run_helpers("""
        const picture = {width: 1000, height: 500};
        const box = {x: 100, y: 100, width: 200, height: 50};
        const corner = {x: 800, y: 450, width: 200, height: 50};
        return [boxAfterKey(box, "ArrowRight", false, picture), boxAfterKey(box, "ArrowUp", false, picture),
                boxAfterKey(box, "ArrowDown", true, picture), boxAfterKey(box, "ArrowLeft", true, picture),
                boxAfterKey(corner, "ArrowRight", false, picture), boxAfterKey(corner, "ArrowRight", true, picture),
                boxAfterKey(box, "a", false, picture), boxAfterKey(box, "toString", false, picture),
                middleBox(picture)];""")
    corner = {"x": 800, "y": 450, "width": 200, "height": 50}
    assert results == [
        {"x": 110, "y": 100, "width": 200, "height": 50}, {"x": 100, "y": 90, "width": 200, "height": 50},
        {"x": 100, "y": 100, "width": 200, "height": 60}, {"x": 100, "y": 100, "width": 190, "height": 50},
        corner, corner, None, None, {"x": 350, "y": 238, "width": 300, "height": 25}]


# --- A5: the privacy rule ---


def test_a_photo_is_sent_only_as_the_covered_picture(run_helpers):
    assert run_helpers("""return [
        fileToSend("photo", null, "COVERED"), fileToSend("photo", "ORIGINAL", "COVERED"),
        fileToSend("photo", "ORIGINAL", null), fileToSend("photo", null, null),
        fileToSend("pdf", "PDF", null), fileToSend("pdf", null, "COVERED"),
        fileToSend("other", "ORIGINAL", "COVERED")];""") == [
        {"data": "COVERED", "name": "bill.jpg"}, {"data": "COVERED", "name": "bill.jpg"},
        None, None, {"data": "PDF", "name": "bill.pdf"}, None, None]


def test_nothing_else_can_put_a_file_into_a_request(script):
    read = function_body(script, "async function readBill(")
    assert "const part = fileToSend(chosen.kind, chosen.pdfFile, covered);" in read
    assert 'const covered = chosen.kind === "photo" ? await exportCovered() : null;' in read
    assert "if (part === null) {" in read
    assert 'body.append("file", part.data, part.name);' in read
    assert script.count("new FormData(") == 1 and script.count(".append(\"file\"") == 1
    # What step 2 keeps of a photo is its pixels, not its file.
    opened = function_body(script, "async function openFile(")
    assert re.findall(r'kind: "(\w+)", pdfFile: (\w+)', opened) == [("pdf", "file"), ("photo", "null")]
    assert script.count("pdfFile: file") == 1
    assert opened.index("if (isPdf(firstBytes)) {") < opened.index("pdfFile: file")
    for storage in ("localStorage", "sessionStorage", "indexedDB", "console.", "sendBeacon",
                    "XMLHttpRequest", "FileReader"):
        assert storage not in script, storage


def test_the_boxes_are_painted_into_the_picture_that_is_sent(script):
    export = function_body(script, "async function exportCovered(")
    painted = export.index('paintBoxes(painted.getContext("2d"), chosen.boxes);')
    assert painted < export.index("canvas.toBlob(done, \"image/jpeg\", attempt[1]);")
    assert "image.size <= maxUploadBytes" in export
    assert script.count("exportCovered()") == 2  # the function, and one call for each read


def test_the_export_tries_less_quality_before_less_size(run_helpers):
    assert run_helpers("return [MAX_LONG_SIDE, EXPORT_TRIES];") == [
        2600, [[2600, 0.92], [2600, 0.85], [2600, 0.75], [2000, 0.75]]]


def test_a_pdf_is_known_by_its_first_bytes(run_helpers):
    assert run_helpers("""return [[0x25, 0x50, 0x44, 0x46, 0x2d], [0xff, 0xd8, 0xff, 0xe0, 0], []].map(isPdf);
        """) == [True, False, False]


# --- A6, A7: the tick ---


def test_without_the_tick_nothing_is_sent(run_helpers, script):
    assert run_helpers("return [tickProblem(true), tickProblem(false), tickProblem(undefined)];") == [
        "", "Please tick this box first. Nothing has been sent.",
        "Please tick this box first. Nothing has been sent."]
    click = script.split('readButton.addEventListener("click"', 1)[1].split("\n    });", 1)[0]
    asked = click.index("tickMessage.textContent = tickProblem(coveredTick.checked);")
    stopped = click.index("return;  // without the tick nothing is made and nothing is sent")
    assert asked < stopped < click.index("reading = true;") < click.index("await readBill();")
    # The click is the only way to a read.
    assert script.count("readBill()") == 2


def test_the_tick_is_needed_for_a_pdf_too_and_starts_empty(html):
    step = section(html, 2)
    tick = step.split('<label class="tick">', 1)[1].split("</label>", 1)[0]
    assert TICK_TEXT in tick and "checked" not in tick
    # Outside the photo tools and the PDF note, so both ways need it.
    assert step.index('id="pdf-note"') < step.index('<label class="tick">')
    pdf = step.split('id="pdf-note" hidden>', 1)[1].split("</div>", 1)[0]
    assert PDF_TEXT in pdf and "Upload a screenshot instead" in pdf


def test_the_reminder_is_only_for_a_photo_without_a_box(run_helpers):
    assert run_helpers('return [nothingCovered("photo", 0), nothingCovered("photo", 1),'
                       ' nothingCovered("pdf", 0)];') == [True, False, False]


def test_the_tick_is_cleared_when_something_may_be_uncovered(script):
    changed = function_body(script, "function boxesChanged(")
    assert "if (mayUncover) {\n        coveredTick.checked = false;" in changed
    calls = re.findall(r"boxesChanged\((.+), (true|false)\);", script)
    assert dict(calls) == {
        '""': "true",  # another file
        '"Box removed."': "true", '"All boxes removed."': "true",
        'event.shiftKey ? "Box resized." : "Box moved."': "true",
        '"Box added."': "false", '"Box added in the middle."': "false",
        '"That was too small for a box. Drag from one corner to the other."': "false",
    }


def test_step_2_is_locked_while_a_bill_is_read(html, script):
    controls = html.split('<fieldset class="plain" id="cover-controls">', 1)[1].split("</fieldset>", 1)[0]
    for name in ("back-to-1", "other-photo", "covered-tick", "read-button"):
        assert f'id="{name}"' in controls
    click = script.split('readButton.addEventListener("click"', 1)[1].split("\n    });", 1)[0]
    assert click.index("coverControls.disabled = true;") < click.index("await readBill();")
    assert "if (file && !reading) {" in script
    assert "if (reading || !event.isPrimary || event.button !== 0) {" in script


# --- A9: is the photo clear enough? ---

ALL_KEY_FIELDS = ["bill_month", "previous_reading", "current_reading", "units_kwh", "variable_amount",
                  "electricity_charges", "current_month_total", "amount_payable_within_due_date"]


def dev_bill(**changes) -> dict:
    bill = json.loads(json.dumps(golden_case("dev-01")["bill"]))
    bill.update(changes)
    return bill


def without_variable_rows() -> list[dict]:
    return [row for row in dev_bill()["charge_rows"] if row["kind"] != "variable"]


def two_meter_rows() -> list[dict]:
    first = dev_bill()["meter_rows"][0]
    second = {"register_name": "Energy - Peak", "previous_reading": None, "current_reading": None,
              "units_kwh": None, "mdi_kw": None}
    return [first, second]


@pytest.mark.parametrize("bill, missing, unclear", [
    (dev_bill(), [], False),
    (dev_bill(bill_month=None, electricity_charges=None), ["bill_month", "electricity_charges"], False),
    (dev_bill(bill_month=None, electricity_charges=None, current_month_total=None),
     ["bill_month", "electricity_charges", "current_month_total"], True),
    # Only the first meter row counts.
    (dev_bill(meter_rows=two_meter_rows()), [], False),
    (dev_bill(meter_rows=two_meter_rows()[::-1]), ["previous_reading", "current_reading", "units_kwh"], True),
    (dev_bill(charge_rows=without_variable_rows()), ["variable_amount"], False),
    # A real 0 was read; it is not missing.
    (dev_bill(amount_payable_within_due_date=0), [], False),
    (dev_bill(meter_rows=[]), ["previous_reading", "current_reading", "units_kwh"], True),
    ({}, ALL_KEY_FIELDS, True),
], ids=["clear", "2-missing", "3-missing", "two-meter-rows", "first-meter-row-empty",
        "no-variable-row", "zero", "no-meter-row", "empty"])
def test_the_unclear_photo_rule(run_helpers, bill, missing, unclear):
    result = run_helpers(f"const missing = missingKeyFields({json.dumps(bill)});"
                         " return [missing, isUnclear(missing)];")
    assert result == [missing, unclear]


def test_an_unclear_photo_offers_two_ways(html, script):
    box = html.split('id="unclear" hidden>', 1)[1].split("\n    </div>", 1)[0]
    assert ">Take a new photo</button>" in box and ">Continue anyway</button>" in box
    assert ('"This photo is hard to read. Please take it again: flat, in good light, the whole page."'
            in script)


def test_missing_boxes_are_marked_in_words(script):
    mark = function_body(script, "function markMissing(")
    assert "Not read. Please fill it in from your bill." in mark
    assert 'input.setAttribute("aria-describedby"' in mark
    assert "clearMissing(event.target);" in function_body(script, "function formChanged(")


# --- numbers and photo are one pair (Amy's point 1) ---


def test_photo_and_numbers_only_change_together(run_helpers):
    result = run_helpers("""
        const a = {bill: "A", photo: "photo A", missing: []};
        const b = {bill: "B", photo: "photo B", missing: []};
        const poor = {bill: "C", photo: "photo C", missing: ["x", "y", "z"]};
        const start = {current: null, waiting: null};
        const first = afterRead(start, a);
        const unclear = afterRead(first, poor);
        return {
          first: first, unclear: unclear,
          otherPhotoOrFailedRead: dropWaiting(unclear),
          continueAnyway: acceptWaiting(unclear),
          nothingWaits: acceptWaiting(first),
          secondGoodRead: afterRead(unclear, b),
          unclearFirst: afterRead(start, poor),
        };""")
    a = {"bill": "A", "photo": "photo A", "missing": []}
    b = {"bill": "B", "photo": "photo B", "missing": []}
    poor = {"bill": "C", "photo": "photo C", "missing": ["x", "y", "z"]}
    assert result == {
        "first": {"current": a, "waiting": None},
        "unclear": {"current": a, "waiting": poor},
        "otherPhotoOrFailedRead": {"current": a, "waiting": None},
        "continueAnyway": {"current": poor, "waiting": None},
        "nothingWaits": {"current": a, "waiting": None},
        "secondGoodRead": {"current": b, "waiting": None},
        "unclearFirst": {"current": None, "waiting": poor},
    }


def test_the_photo_kept_is_the_very_picture_that_was_sent(script):
    read = function_body(script, "async function readBill(")
    # One export per read; the same object goes into the request and into the pair.
    assert read.count("exportCovered()") == 1
    assert "return showReading(reply, covered);" in read
    show = function_body(script, "function showReading(")
    assert "bill: reply.bill, photo: photo," in show
    # Choosing another photo and starting a read only drop what waits.
    assert "readings = dropWaiting(readings);" in function_body(script, "async function choose(")
    changes = re.findall(r"readings = (\w+)\(", script)
    assert sorted(set(changes)) == ["acceptWaiting", "afterRead", "dropWaiting"]
