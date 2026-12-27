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
from app.schemas import BillRecord, ChargeRow, MeterRow, UsageMonth
from app.services.checks import check_a4, run_checks
from app.services.tariff import TARIFF_FILE, load_tariffs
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


(PROMISE, TICK_TEXT, NOT_COVERED, PDF_TEXT, NO_SCRIPT,
 ALL_OK, COMPARE_FIRST, CONFIRMED) = f6_legal_lines()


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
    assert all(f'<section id="step-{step}" hidden>' in html for step in (2, 3, 4))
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


# --- the whole script, run with a stand-in page ---

# Only what the script needs from a browser: elements that remember what was set,
# canvases that remember what was painted, and requests that are only recorded.
STAND_IN_PAGE = """
class Element {
  constructor(id) { this.id = id; this.dataset = {}; this.listeners = []; this.ops = [];
    this.hidden = HIDDEN_IDS.includes(id); this.textContent = ""; this.value = ""; this.files = []; }
  addEventListener(type, run, options) { this.listeners.push({type, run, options}); }
  fire(type, event = {}) { this.listeners.filter(l => l.type === type).forEach(l => l.run(event)); }
  querySelector() { return new Element(""); }
  querySelectorAll() { return []; }
  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  append() {} replaceChildren() {} focus() {} click() {} scrollIntoView() {} setPointerCapture() {}
  getBoundingClientRect() { return {left: 0, top: 0, width: this.width || 1, height: this.height || 1}; }
  getContext() {
    const ops = this.ops, lines = this.lines = this.lines || [];
    return {globalAlpha: 1, setLineDash() {}, drawImage() { ops.push("image"); },
      strokeRect(...box) { lines.push([this.strokeStyle, this.lineWidth, ...box]); },
      fillRect(...box) { ops.push([this.fillStyle, this.globalAlpha, ...box]); }};
  }
  toBlob(done) {
    exported.push(this.ops); exportedLines.push(...this.lines); done(new Blob(["jpeg " + exported.length]));
  }
}
const exported = [], exportedLines = [], requests = [], elements = {};
const document = {
  getElementById(id) { return elements[id] = elements[id] || new Element(id); },
  createElement() { return new Element(""); }, addEventListener() {},
};
const window = {addEventListener() {}};
const createImageBitmap = async () => ({width: 1000, height: 1400, close() {}});
let answer = async () => ({ok: true, status: 200,
  json: async () => ({document_type: "ke_bill", read_by: "gemini", bill: GOOD_BILL})});
const fetch = (url) => { requests.push(url); return answer(); };
"""
STAND_IN_ACTIONS = """
// The form and the free /check have their own tests.
buildForm = markMissing = askForHints = function () {};
const $ = (id) => document.getElementById(id);
const settle = () => new Promise(done => setTimeout(done, 20));
async function pick(bytes, input = $("file-input")) {
  input.files = [new Blob([bytes])]; input.value = "the original file"; input.fire("change"); await settle();
}
const pointer = (type, x, y, isPrimary = true, pointerType = "mouse") => coverCanvas.fire(type,
  {clientX: x, clientY: y, isPrimary: isPrimary, button: 0, pointerId: isPrimary ? 1 : 2, pointerType: pointerType});
function drawBox(pointerType = "mouse") {
  pointer("pointerdown", 100, 200, true, pointerType); pointer("pointermove", 200, 250, true, pointerType);
  pointer("pointerup", 300, 260, true, pointerType);
}
// Is the touch kept from the browser (true) or left to it for scrolling and zooming (false)?
function touchTaken(fingers) {
  let taken = false;
  coverCanvas.fire("touchmove", {touches: {length: fingers}, preventDefault() { taken = true; }});
  return taken;
}
const drawButtonNow = () => [drawButton["aria-pressed"], drawButton.textContent, coverCanvas.dataset.drawing];
async function read() { $("covered-tick").checked = true; $("read-button").fire("click"); await settle(); }
"""


@pytest.fixture(scope="module")
def run_page(html, script, tmp_path_factory):
    """run_page(js) runs the page's whole script with a stand-in page, then js.

    Example: run_page('await pick("%PDF-1.7"); return $("pdf-note").hidden;') -> False
    """
    node = node_or_skip()
    hidden = re.findall(r'<[^>]*\bid="([^"]+)"[^>]*\shidden[\s>]', html)
    assert "pdf-note" in hidden and "read-button" not in hidden
    values = f"const HIDDEN_IDS = {json.dumps(hidden)}, GOOD_BILL = {json.dumps(dev_bill())};"
    path = tmp_path_factory.mktemp("node_f6_page") / "f6_page.js"

    def run(js: str):
        path.write_text("(async function () {" + "\n".join((values, STAND_IN_PAGE, script, STAND_IN_ACTIONS, js))
                        + "\n})().then(result => console.log(JSON.stringify(result)));", encoding="utf-8")
        finished = subprocess.run([node, str(path)], capture_output=True, text=True,
                                  encoding="utf-8", timeout=60)
        assert finished.returncode == 0, finished.stderr
        return json.loads(finished.stdout)

    return run


def test_one_finger_on_the_photo_is_never_taken_for_a_swipe(run_page):
    # Chrome swallowed the next tap, e.g. on the tick box. Two fingers must still zoom.
    assert run_page("""
        const moves = coverCanvas.listeners.filter(l => l.type === "touchmove");
        await pick("photo"); drawButton.fire("click");
        return [moves.map(l => l.options), touchTaken(1), touchTaken(2)];""") == [
        [{"passive": False}], True, False]


def test_a_second_finger_never_leaves_a_box_and_keeps_drawing_on(run_page):
    assert run_page("""
        await pick("photo"); drawButton.fire("click");
        const finger = (type, x, y, first = true) => pointer(type, x, y, first, "touch");
        finger("pointerdown", 100, 200); finger("pointermove", 160, 260);  // the first finger moved a little
        const before = coverCanvas.ops.at(-1)[0];
        finger("pointerdown", 400, 500, false);
        const after = coverCanvas.ops.at(-1);
        finger("pointermove", 80, 180); finger("pointerup", 80, 180); finger("pointercancel", 80, 180);
        const zoomed = [chosen.boxes.length, coverCanvas.ops.at(-1), drawing];
        drawBox("touch");  // no second tap needed after the zoom
        return [before, after, zoomed, chosen.boxes.length];""") == ["#000", "image", [0, "image", True], 1]


# --- "Draw a box": a finger scrolls, unless the person asked for a box ---

DRAW_OFF = ["false", "Draw a box", "off"]
DRAW_ON = ["true", "Now drag on the photo", "on"]


@pytest.mark.parametrize("kind", ["touch", "pen"])
def test_scrolling_over_the_photo_makes_no_box(run_page, kind):
    assert run_page(f"""
        await pick("photo"); const words = boxStatus.textContent, painted = coverCanvas.ops.length;
        drawBox("{kind}");
        return [chosen.boxes.length, boxStatus.textContent === words, coverCanvas.ops.length === painted,
                touchTaken(1), touchTaken(2), drawButtonNow()];""") == [0, True, True, False, False, DRAW_OFF]


@pytest.mark.parametrize("kind", ["touch", "pen"])
def test_one_tap_on_the_button_allows_one_box(run_page, kind):
    assert run_page(f"""
        await pick("photo"); drawButton.fire("click"); const on = drawButtonNow();
        drawBox("{kind}"); const one = [chosen.boxes.length, drawButtonNow()];
        drawBox("{kind}"); const still = chosen.boxes.length;
        drawButton.fire("click"); drawBox("{kind}");
        return [on, one, still, chosen.boxes.length];""") == [DRAW_ON, [1, DRAW_OFF], 1, 2]


def test_a_second_tap_on_the_button_switches_it_off(run_page):
    assert run_page("""
        await pick("photo"); drawButton.fire("click"); drawButton.fire("click"); drawBox("touch");
        return [drawButtonNow(), chosen.boxes.length];""") == [DRAW_OFF, 0]


def test_a_box_that_is_too_small_leaves_the_button_on(run_page):
    assert run_page("""
        await pick("photo"); drawButton.fire("click");
        pointer("pointerdown", 100, 200, true, "touch"); pointer("pointerup", 101, 201, true, "touch");
        return [chosen.boxes.length, boxStatus.textContent.startsWith("That was too small"), drawButtonNow()];
        """) == [0, True, DRAW_ON]


def test_a_mouse_draws_without_the_button(run_page):
    assert run_page("""
        await pick("photo"); drawBox("mouse"); drawBox("mouse");
        return [chosen.boxes.length, drawButtonNow()];""") == [2, DRAW_OFF]


@pytest.mark.parametrize("other", ["another photo", "%PDF-1.7"])
def test_choosing_another_file_switches_the_button_off(run_page, other):
    assert run_page(f"""
        await pick("photo"); drawButton.fire("click"); await pick("{other}");
        return drawButtonNow();""") == DRAW_OFF


def test_the_style_leaves_the_finger_alone_unless_drawing(page, html, script):
    style = page.split("<style>", 1)[1].split("</style>", 1)[0]
    # The only rule about touch, and only while the button is on.
    assert style.count("touch-action") == 1 and "touch-action" not in script and "touch-action" not in html
    assert ('#cover-canvas[data-drawing="on"] { touch-action: pinch-zoom; outline: 4px solid var(--accent); }'
            in style)
    assert "@media (hover: none) and (pointer: coarse) { #add-box, #keyboard-help { display: none; } }" in style
    step = section(html, 2)
    assert '<button type="button" id="draw-button" aria-pressed="false">Draw a box</button></div>\n        <canvas' in step
    assert 'tap "Draw a box", then drag' in step and "With a mouse: just drag on the photo." in step


def test_the_dashed_line_runs_around_the_last_box_and_is_never_sent(run_page, page):
    # Inside a thin box it looked as if the text was not covered.
    accent, width, x, y, wide, high = run_page("""
        await pick("photo"); drawBox(); return coverCanvas.lines.at(-1);""")
    assert f"--accent: {accent};" in page
    inner = (x + width / 2, y + width / 2, x + wide - width / 2, y + high - width / 2)
    assert inner == (100, 200, 300, 260)  # the inner edge of the line is the edge of the box
    assert run_page('await pick("photo"); drawBox(); await read(); return [exported.length, exportedLines];') == [1, []]


def test_the_sent_picture_has_a_white_ground_and_solid_black_boxes(run_page):
    # Everything painted into the picture that is sent, in this order. Under a
    # see-through box the name could be read; without the white, a see-through PNG turns black.
    white = ["#fff", 1, 0, 0, 1000, 1400]
    assert run_page("""
        await pick("photo"); drawBox();
        await read();
        return [chosen.picture.ops, exported, requests.length];""") == [
        [white, "image"], [[white, "image", ["#000", 1, 100, 200, 200, 60]]], 1]


def test_the_inputs_do_not_keep_the_original_file(run_page):
    assert run_page("""
        await pick("photo"); await pick("photo", $("camera-input"));
        return [$("file-input").value, $("camera-input").value, choiceNumber];""") == ["", "", 2]


@pytest.mark.parametrize("answer", [
    '({ok: false, status: 503, json: async () => ({error: {code: "x", message: "Not now."}})})',
    '({ok: false, status: 504, json: async () => { throw new Error("no JSON"); }})',
    '{ throw new Error("no connection"); }',
    '({ok: true, status: 200, json: async () => ({document_type: "not_a_bill", bill: null})})',
], ids=["server-error", "platform-error", "no-connection", "not-a-bill"])
def test_a_failed_read_keeps_the_numbers_and_their_photo(run_page, answer):
    assert run_page("""
        await pick("photo"); await read();
        const pair = readings.current, photo = coveredPhoto.src;
        showStep(2);
        answer = async () => """ + answer + """;
        await read();
        return [requests.length, pair !== null && readings.current === pair, coveredPhoto.src === photo,
                continueButton.hidden, statusLine.textContent.endsWith(PREVIOUS_FORM)];""") == [
        2, True, True, False, True]


def test_choosing_a_new_photo_does_not_touch_the_photo_of_step_3(run_page):
    assert run_page("""
        await pick("photo"); await read();
        const photo = coveredPhoto.src;
        await pick("another photo");
        return [photo.startsWith("blob:"), coveredPhoto.src === photo, photoBox.hidden, currentStep];""") == [
        True, True, False, 2]


def test_a_second_click_never_pays_for_a_second_read(run_page):
    # The button is disabled too; this is the guard for a click that was already on its way.
    assert run_page("""
        await pick("photo");
        const good = answer; let reply;
        answer = () => new Promise(done => { reply = done; });
        await read(); await read();
        const whileReading = requests.length;
        reply(await good()); await settle();
        return [whileReading, requests.length, currentStep];""") == [1, 1, 3]


def test_the_pdf_warning_shows_for_a_pdf_and_only_then(run_page):
    assert run_page("""
        const shown = () => [!pdfNote.hidden, !photoTools.hidden];
        await pick("%PDF-1.7"); const pdf = shown();
        await pick("photo"); return [pdf, shown()];""") == [[True, False], [False, True]]


# ----- part B: steps 3 and 4 -----


# --- B1: one step at a time ---


def test_only_one_step_is_visible_and_its_heading_gets_the_focus(html, script):
    headings = re.findall(r'<h2 tabindex="-1">(Step \d of 4: [^<]+)</h2>', html)
    assert headings == ["Step 1 of 4: Add your bill", "Step 2 of 4: Cover your personal details",
                        "Step 3 of 4: Confirm a few numbers", "Step 4 of 4: Your result"]
    assert 'const STEP_IDS = ["step-1", "step-2", "step-3", "step-4"];' in script
    show = function_body(script, "function showStep(")
    assert "document.getElementById(id).hidden = index + 1 !== number;" in show
    for step in (2, 3, 4):
        assert f'id="back-to-{step - 1}">Back</button>' in section(html, step)
        assert (f'document.getElementById("back-to-{step - 1}").addEventListener("click", '
                f"function () {{ showStep({step - 1}); }});") in script


def test_going_back_never_touches_the_numbers(script):
    show = function_body(script, "function showStep(")
    for change in ("buildForm", "readings =", "forgetBill", "replaceChildren", "rowIds ="):
        assert change not in show, change
    assert 'continueButton.addEventListener("click", function () { showStep(3); });' in script


# --- B2: the photo in step 3 ---


def test_the_photo_changes_only_with_the_form(script):
    # Amy's point 1: one place gives the form new numbers, and it gives the photo too.
    show = function_body(script, "function showCurrentReading(")
    assert "const now = readings.current;" in show
    assert show.index("buildForm(now.bill);") < show.index("showPhoto(now.photo);")
    assert script.count("showPhoto(") == 3  # the function, this call, and "Check another bill"
    assert "showPhoto(null);" in function_body(script, "function forgetBill(")
    photo = function_body(script, "function showPhoto(")
    assert "photoUrl = URL.createObjectURL(photo);" in photo  # no canvas, no second export
    assert photo.index("URL.revokeObjectURL(photoUrl);") < photo.index("URL.createObjectURL(photo)")
    assert script.count("createObjectURL(") == 1


def test_the_photo_zooms_inside_its_own_box(page, html, script):
    assert "#photo-box { overflow: auto;" in page
    assert "const PHOTO_ZOOM = 2.5;" in script
    step = section(html, 3)
    assert '<p class="message" id="pdf-compare" hidden>Compare with your PDF.</p>' in step
    # Above the numbers in the page's order, beside them on a wide screen.
    assert step.index('id="photo-box"') < step.index('id="bill-form"')
    assert ".compare { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);" in page


# --- B3: key numbers first, one box per field, everything collected ---


def test_the_key_numbers_are_visible_and_the_rest_is_folded(html, run_helpers):
    form = section(html, 3).split('<form id="bill-form"', 1)[1]
    above, folded = form.split('<details id="other-numbers">', 1)
    assert 'data-group="key_month"' in above and 'data-list="meter_rows_key"' in above
    assert 'data-group="key_payable"' in above
    groups = run_helpers("return [FIELD_GROUPS.key_month, FIELD_GROUPS.key_payable, rowParts('meter_rows')[0]];")
    names = [field[0] for field in groups[0] + groups[2]["fields"] + groups[1]]
    assert names == ["bill_month", "previous_reading", "current_reading", "units_kwh",
                     "amount_payable_within_due_date"]
    for group in ("details", "charges_total", "taxes_total", "totals"):
        assert f'data-group="{group}"' in folded and f'data-group="{group}"' not in above


def test_every_field_has_exactly_one_box(run_helpers, html):
    fields, parts, places = run_helpers("""
        const names = [];
        Object.keys(FIELD_GROUPS).forEach(g => FIELD_GROUPS[g].forEach(f => names.push(f[0])));
        const parts = {}, places = [];
        Object.keys(ROW_LISTS).forEach(function (list) {
          parts[list] = [].concat(...rowParts(list).map(p => p.fields.map(f => f[0])));
          rowParts(list).forEach(p => places.push(p.place));
        });
        return [names, parts, places];""")
    lists = {"meter_rows": MeterRow, "charge_rows": ChargeRow, "tax_rows": ChargeRow,
             "usage_history": UsageMonth}
    # sorted lists, not sets: a second box for the same field would show here.
    assert sorted(fields) == sorted(set(BillRecord.model_fields) - set(lists) - {"previous_reading_date"})
    for name, model in lists.items():
        assert sorted(parts[name]) == sorted(model.model_fields), name
    for place in places:
        assert html.count(f'data-list="{place}"') == 1, place


# Fills made-up boxes from a bill the way the page does, and collects them again.
FORM = """
    const boxes = {};
    let rowIds = NO_ROWS, last = 0;
    function add(list, values) {
      last += 1;
      rowIds = withRow(rowIds, list, last);
      rowParts(list).forEach(p => p.fields.forEach(f => { boxes[boxId(list, last, f[0])] = toBox(f[2], values[f[0]]); }));
      return last;
    }
    function remove(list, id) {
      rowIds = withoutRow(rowIds, list, id);
      Object.keys(boxes).filter(k => k.startsWith(list + "-" + id + "-")).forEach(k => { delete boxes[k]; });
    }
    function collect() {
      return assembleBill(rowIds, function (id, kind) {
        if (!(id in boxes)) { throw new Error("no box " + id); }
        const result = parseBox(kind, boxes[id]);
        if (result.error) { throw new Error(id + ": " + result.error); }
        return result.value;
      });
    }
    function fill(bill) {
      Object.keys(FIELD_GROUPS).forEach(g => FIELD_GROUPS[g].forEach(f => { boxes["field-" + f[0]] = toBox(f[2], bill[f[0]]); }));
      Object.keys(ROW_LISTS).forEach(list => (bill[list] || []).forEach(v => add(list, v)));
    }
"""


@pytest.mark.parametrize("case_id", ["dev-01", "dev-03", "dev-09"])
def test_every_field_goes_through_the_boxes_and_back(run_helpers, case_id):
    bill = golden_case(case_id)["bill"]
    collected = run_helpers(FORM + f"fill({json.dumps(bill)}); return collect();")
    expected = BillRecord.model_validate(bill).model_dump(mode="json")
    assert set(collected) == set(BillRecord.model_fields)
    assert BillRecord.model_validate(collected).model_dump(mode="json") == expected


def meter_row(register: str, start: float) -> dict:
    return {"register_name": register, "previous_reading": start, "current_reading": start + 10,
            "units_kwh": 10, "mdi_kw": start / 100}


def test_removing_a_meter_row_never_mixes_two_rows(run_helpers):
    # Amy's point 3: the parts of a row are linked by a fixed id, not by its number.
    first, second, third = (meter_row("Energy", 100), meter_row("Energy - Off Peak", 200),
                            meter_row("Energy - Peak", 300))
    new = meter_row("Energy", 400)
    after_remove, after_add, ids = run_helpers(FORM + f"""
        fill({json.dumps(dev_bill(meter_rows=[first, second, third]))});
        const removed = rowIds.meter_rows[0];
        remove("meter_rows", removed);
        const afterRemove = collect().meter_rows;
        const added = add("meter_rows", {json.dumps(new)});
        return [afterRemove, collect().meter_rows, [removed, added, last]];""")
    assert after_remove == [second, third]
    assert after_add == [second, third, new]
    assert ids[1] == ids[2] and ids[1] > ids[0]  # a new id, never the old one again


def test_both_parts_of_a_row_are_added_and_removed_together(script):
    add = function_body(script, "function addRow(")
    assert "rowIds = withRow(rowIds, listName, rowId);" in add
    assert "rowParts(listName).forEach(" in add and "row.dataset.rowId = rowId;" in add
    remove = function_body(script, "function removeRow(")
    assert "rowIds = withoutRow(rowIds, listName, rowId);" in remove
    assert "querySelectorAll('[data-row-id=\"' + rowId + '\"]')" in remove
    # No other way to add, remove or find a row.
    assert len(re.findall(r"= withRow\(", script)) == 1 and len(re.findall(r"= withoutRow\(", script)) == 1
    assert script.count("rowCounter += 1;") == 1 and "rowCounter = " not in script.replace(
        "let rowCounter = 0;", "")
    assert "const bill = assembleBill(rowIds, function (id) {" in function_body(script, "function collectBill(")


# --- B4: hints ---


def a_check(check_id: str, *statuses: str) -> dict:
    return {"id": check_id, "title": check_id, "status": "warn", "message": "One. Two.",
            "parts": [{"status": status} for status in statuses]}


@pytest.fixture(scope="module")
def tariffs():
    return load_tariffs(TARIFF_FILE)


def report_for(tariffs, **changes) -> dict:
    return run_checks(BillRecord.model_validate(dev_bill(**changes)), tariffs).model_dump(mode="json")


def test_every_check_has_a_block_that_exists(run_helpers, html, tariffs):
    blocks = run_helpers("return CHECK_BLOCKS;")
    assert set(blocks) == {check["id"] for check in report_for(tariffs)["checks"]}
    named = {name for block in blocks.values() for name in (block if isinstance(block, list) else [block])}
    for name in named:
        assert html.count(f'data-block="{name}"') == 1, name
    assert [check_id for check_id, block in blocks.items() if isinstance(block, list)] == ["A4"]


@pytest.mark.parametrize("statuses, block", [
    (("warn", "ok", "ok", "ok"), "charges"),
    (("ok", "warn", "ok", "ok"), "taxes"),
    (("ok", "ok", "warn", "ok"), "totals"),
    (("ok", "ok", "ok", "warn"), "totals"),
    (("ok", "warn", "warn", "ok"), "taxes"),  # the first one decides
    (("ok", "cant_check", "ok", "warn"), "taxes"),
], ids=["charge-rows", "tax-rows", "month-total", "payable", "two-parts", "cant-check"])
def test_a4_opens_the_block_of_its_first_part_that_is_not_ok(run_helpers, statuses, block):
    # Amy's point 4.
    assert run_helpers(f"return blockForCheck({json.dumps(a_check('A4', *statuses))});") == block


def test_the_real_a4_has_its_parts_in_the_order_the_page_expects(run_helpers):
    # If checks.py ever changed the order, "Show me" would open a wrong block.
    labels = [part.label for part in check_a4(BillRecord.model_validate(dev_bill())).parts]
    assert labels == ["Charge rows add up to Electricity Charges", "Tax rows add up to Taxes and Duties",
                      "Electricity Charges + Taxes and Duties = Electricity Charges for current month",
                      "Amount Payable within Due Date = Electricity Charges for current month"]
    assert run_helpers("return CHECK_BLOCKS.A4;") == ["charges", "taxes", "totals", "totals"]


def test_hint_lines_name_what_does_not_fit(run_helpers, tariffs):
    good = report_for(tariffs)
    wrong = report_for(tariffs, taxes_and_duties=1.0, no_of_months=None)
    lines = run_helpers(f"return [{json.dumps(good)}, {json.dumps(wrong)}, null,"
                        ' {status: "refused", reason: "tou", message: "x"}].map(hintLines);')
    assert lines[0] == {"fits": True, "warn": [], "cantCheck": []}
    assert lines[1]["fits"] is False
    assert {"id": "A4", "text": "At least one total does not match the rows above it.",
            "block": "taxes"} in lines[1]["warn"]
    assert lines[1]["cantCheck"] == [{
        "id": "M2", "text": "The number of months is missing, so this could not be checked.",
        "block": "details"}]
    assert lines[2:] == [None, None]  # no reply or a refusal: step 3 works without hints


def test_a_late_hint_is_dropped(run_helpers):
    # Amy's point 2: also when no number was edited.
    assert run_helpers("""
        const sent = {form: 3, read: 1, resultAsked: false};
        return [sent, {form: 3, read: 1, resultAsked: true}, {form: 4, read: 1, resultAsked: false},
                {form: 3, read: 2, resultAsked: false}].map(now => hintStillWanted(sent, now));""") == [
        True, False, False, False]


def test_the_hint_call_never_gets_in_the_way(script):
    ask = function_body(script, "async function askForHints(")
    for touch in ("checking =", "checkButton", "checkMessage", "focus()", "showStep", "showReport",
                  "disabled", "report."):
        assert touch not in ask, touch
    # Nothing is shown before the question whether it is still wanted.
    assert ask.index("if (!hintStillWanted(sent, hintMoment())) {") < ask.index("showHints(lines);")
    submit = script.split('billForm.addEventListener("submit"', 1)[1].split("\n    });", 1)[0]
    # The click counts first, before anything can stop it.
    assert submit.index("resultAsked = true;") < submit.index("if (checking) {")
    assert "resultAsked = false;" in function_body(script, "function buildForm(")
    # One call per reading, not awaited.
    assert script.count("askForHints(") == 2
    assert "\n      askForHints(now.bill);" in script


def test_an_edit_takes_back_that_the_numbers_fit(script):
    assert "markHintsOld();" in function_body(script, "function formChanged(")
    old = function_body(script, "function markHintsOld(")
    assert 'if (hintsBox.dataset.fits === "true") {\n        hideHints();' in old
    assert "hintsOld.hidden = false;" in old


# --- B5, B7: the buttons ---


def test_the_buttons_of_steps_3_and_4(html, script):
    assert '<button type="submit" class="primary" id="check-button">Yes, show my result</button>' in section(html, 3)
    step = section(html, 4)
    assert ">Fix a number</button>" in step and ">Check another bill</button>" in step
    assert 'getElementById("fix-button").addEventListener("click", function () { showStep(3); });' in script
    another = script.split('getElementById("another-button")', 1)[1].split("});", 1)[0]
    assert another.index("forgetBill();") < another.index("showStep(1);")
    # Since F5 the two messages and the contacts stand between the report and these buttons.
    parts = ['<section id="report" hidden>', 'id="report-note" hidden>', '<section id="ask-ke" hidden>',
             '<details id="own-message" hidden>', '<section id="where-to-send" hidden>',
             ">Fix a number</button>", ">Check another bill</button>"]
    places = [step.index(part) for part in parts]
    assert places == sorted(places)


# --- B6: the result ---


def verdict_of(run_helpers, report: dict) -> dict:
    return run_helpers(f"return verdict({json.dumps(report)});")


def test_verdict_ok(run_helpers, tariffs):
    report = report_for(tariffs)
    assert report["overall"] == "ok"
    assert verdict_of(run_helpers, report) == {
        "title": "We found nothing to question.", "text": ALL_OK, "cantCheck": []}


def test_verdict_counts_the_warnings(run_helpers, tariffs):
    one = report_for(tariffs, bill_charge_mode="AVG")
    several = report_for(tariffs, bill_charge_mode="AVG", taxes_and_duties=1.0, lps_5_amount=1.0)
    assert verdict_of(run_helpers, one) == {
        "title": "1 thing to look at.", "text": COMPARE_FIRST, "cantCheck": []}
    warned = sum(check["status"] == "warn" for check in several["checks"])
    assert warned > 1
    assert verdict_of(run_helpers, several)["title"] == f"{warned} things to look at."


def test_verdict_incomplete_is_never_ok_and_names_what_is_missing(run_helpers, tariffs):
    report = report_for(tariffs, no_of_months=None)
    assert report["overall"] == "incomplete"
    assert verdict_of(run_helpers, report) == {
        "title": "We could not check everything.", "text": report["summary"],
        "cantCheck": ["One month billed: The number of months is missing, so this could not be checked."]}


def test_cant_check_is_named_next_to_a_warning_too(run_helpers, tariffs, script):
    report = report_for(tariffs, no_of_months=None, bill_charge_mode="AVG")
    words = verdict_of(run_helpers, report)
    assert words["title"] == "1 thing to look at."
    assert len(words["cantCheck"]) == 1 and words["cantCheck"][0].startswith("One month billed: ")
    block = function_body(script, "function verdictBlock(")
    assert "words.cantCheck.forEach(" in block and 'make("details")' not in block
    assert 'const COULD_NOT_CHECK = "We could not check these:";' in script


def test_cant_check_is_really_shown_in_the_result(run_helpers, tariffs, script):
    """Runs the page's own display functions with a small stand-in for the DOM.

    The two tests above look at the words. This one fails when the words are
    right but the page does not put them on the screen.
    """
    report = report_for(tariffs, no_of_months=None)
    functions = "\n".join(function_body(script, f"function {name}(") + "\n}" for name in (
        "verdictBlock", "allChecksBlock", "sortedChecks"))
    constants = "\n".join(re.search(rf"const {name} = .*?;", script)[0] for name in (
        "COULD_NOT_CHECK", "STATUS_ORDER"))
    shown = run_helpers("""
        function make(tag, text) {
          return {tag: tag, text: text || "", dataset: {}, inside: [],
                  append(...parts) { this.inside.push(...parts); }};
        }
        function checkBlock(check) { return make("article", check.id + " " + check.status); }
        function comparisonBlock() { return make("table"); }
        function texts(block) { return [block.text].concat(...block.inside.map(texts)).filter(Boolean); }
        """ + constants + "\n" + functions + f"""
        const reply = {json.dumps(report)};
        return [texts(verdictBlock(verdict(reply))), texts(allChecksBlock(reply))];""")
    assert shown[0][-2:] == [
        "We could not check these:",
        "One month billed: The number of months is missing, so this could not be checked."]
    # The closed list holds every check, what could not be checked first.
    assert shown[1][:2] == ["See all 9 checks", "M2 cant_check"]
    assert sorted(line.split()[0] for line in shown[1][1:]) == [
        "A1", "A2", "A3", "A4", "A5", "M1", "M2", "R1", "R2"]


def test_the_three_total_lines(run_helpers):
    comparison = {"total": {"charged": 9465.0, "expected": 8625.0, "difference": 840.0}}
    assert run_helpers(f"return totalLines({json.dumps(comparison)});") == [
        ["You were charged", "Rs 9,465.00"], ["Official rates give", "Rs 8,625.00"],
        ["Difference", "Rs 840.00"]]


def test_the_result_has_its_parts_in_order(script):
    show = function_body(script, "function showReport(")
    parts = ["verdictBlock(verdict(reply))", "totalsBlock(", 'if (check.status === "warn") {',
             "allChecksBlock(reply)", "sourceBlock(", "reportNote.hidden = false;"]
    places = [show.index(part) for part in parts]
    assert places == sorted(places)
    everything = function_body(script, "function allChecksBlock(")
    assert '"See all " + reply.checks.length + " checks"' in everything
    assert "block.open" not in everything  # closed
    assert "Fixed and unit charges only." in script


def test_the_note_under_every_report(html):
    note = html.split('id="report-note" hidden>', 1)[1].split("</div>", 1)[0]
    assert f"<p>{CONFIRMED}</p>" in note
    assert "<details" not in note  # nothing that must be seen is folded
    # Since F5 step 4 has one closed block, the general message, and it comes after the note.
    assert re.findall("<details[^>]*>", section(html, 4)) == ['<details id="own-message" hidden>']
    assert section(html, 4).index(note) < section(html, 4).index("<details")


@pytest.mark.parametrize("line", [ALL_OK, COMPARE_FIRST])
def test_the_page_uses_the_legal_lines_of_the_result(script, line):
    assert f'"{line}"' in script


# --- B8, B9: words and look ---


@pytest.mark.parametrize("words", ["error by k-electric", "overcharged", "undercharged", "refund",
                                   "proof", "guaranteed"])
def test_the_page_never_blames_or_promises(page, words):
    assert words not in page.lower()


def test_the_page_loads_nothing_from_elsewhere(page):
    # No CDN, no font, no logo: the only outside address is the README link.
    assert re.findall(r'(?:src|href)="([^"]+)"', page) == [
        "https://github.com/ameema28/ke-bill-checker#privacy-and-data-policy"]
    assert "@import" not in page and "url(" not in page


def test_buttons_are_large_enough_for_a_finger(page):
    style = page.split("<style>", 1)[1].split("</style>", 1)[0]
    assert "button { font: inherit; min-height: 44px;" in style
    assert "body { font-family: system-ui, sans-serif;" in style
