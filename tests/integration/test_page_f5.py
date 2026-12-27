"""The page after F5: the message to K-Electric in step 4 (AC B1 to B11).

Two kinds of tests: some read the HTML, the others run the page's whole script
in Node with a stand-in page (from test_page_f6.py). The stand-in here also
writes down every request with its body, every focus and every selection, and
has a clipboard that can work, refuse or be missing. A real browser was used by
hand on top of this (docs/DEPLOY.md, headless Chrome).
"""
import json
import re
import subprocess

import pytest

from app.models.api import CheckRequest, ComplaintDraft, NothingFlagged
from app.schemas import BillRecord
from app.services.checks import find_refusal, run_checks
from app.services.complaint import write_draft
from app.services.tariff import load_tariffs
from tests.fakes import golden_case
from tests.integration.test_page_f3 import function_body, node_or_skip
from tests.integration.test_page_f6 import (  # noqa: F401 (page, script, html, run_helpers: fixtures)
    REPO_ROOT,
    STAND_IN_PAGE,
    html,
    page,
    run_helpers,
    script,
    section,
)

F5_HEADING = "## The message to K-Electric (F5, shown from 0.8.0)"
COMPLAINT_URL = "/api/v1/bills/complaint"
TICK_NEEDED = "Please tick this box first. Nothing has been sent."
REMINDER = "Copied. Don't forget the words in [brackets]."
COPY_YOURSELF = "Please copy the marked text yourself."
BLOCK_1_BOXES = ["draft-subject", "draft-body"]
BLOCK_2_BOXES = ["own-subject", "own-body"]
MESSAGE_BOXES = BLOCK_1_BOXES + BLOCK_2_BOXES


def legal_part() -> str:
    text = (REPO_ROOT / "docs" / "LEGAL_TEXT.md").read_text(encoding="utf-8")
    return text.split(F5_HEADING, 1)[1].split("\n## ", 1)[0]


LEGAL_LINES = [line[2:] for line in legal_part().splitlines() if line.startswith("- ")]
(AGAIN, COMPARED, FILL_IN, ONLY_FLAGGED, MAY_GO_UP, MANY_POINTS_TEXT,
 COPIED, COPIED_REMINDER, COPIED_NOT, CANT_SEE) = LEGAL_LINES[:10]
CONTACT_LINES = LEGAL_LINES[10:]
OWN_SUBJECT = "Question about my electricity bill for [bill month]"
OWN_BODY = legal_part().split("```\n", 1)[1].split("\n```", 1)[0]


# --- real replies of the server, for the stand-in page ---

TARIFFS = load_tariffs(REPO_ROOT / "tariffs" / "ke_residential.yaml")


def dev_bill(case_id: str, **changes) -> dict:
    assert case_id.startswith("dev-")  # never a held-out case
    return {**golden_case(case_id)["bill"], **changes}


def check_reply(bill: dict) -> dict:
    request = CheckRequest(document_type="ke_bill", bill=bill)
    reply = find_refusal(request.document_type, request.bill) or run_checks(request.bill, TARIFFS)
    return reply.model_dump(mode="json")


def complaint_reply(bill: dict) -> dict:
    record = BillRecord.model_validate(bill)
    return write_draft(record, run_checks(record, TARIFFS)).model_dump(mode="json")


ONE_POINT = dev_bill("dev-09")
OK_BILL = dev_bill("dev-01")
INCOMPLETE = dev_bill("dev-01", bill_charge_mode=None)
REFUSED = dev_bill("dev-01", no_of_months=2)
BILLS = {"worth_checking": ONE_POINT, "ok": OK_BILL, "incomplete": INCOMPLETE, "refused": REFUSED}


# --- the stand-in page ---

FETCH_LINE = "const fetch = (url) => { requests.push(url); return answer(); };"
assert STAND_IN_PAGE.count(FETCH_LINE) == 1
STAND_IN = STAND_IN_PAGE.replace(
    FETCH_LINE,
    "const fetch = (url, options = {}) => { requests.push([url, options.body]); return answer(url); };",
) + """
const focused = [], selected = [], clipboard = [];
Element.prototype.remove = function () {};
Element.prototype.focus = function () { focused.push(this.id); };
Element.prototype.select = function () { selected.push(this.id); };
const navigator = {clipboard: {writeText: async (text) => { clipboard.push(text); }}};
"""
ACTIONS = """
const $ = (id) => document.getElementById(id);
const settle = () => new Promise(done => setTimeout(done, 5));
const json = (reply, status = 200) => async () => ({ok: status < 400, status: status, json: async () => reply});
// Press "Yes, show my result" for this bill and get this reply.
async function result(name) {
  currentStep = 3;
  hideReport();  // as the submit handler does
  answer = json(REPLIES[name]);
  await sendCheck(BILLS[name], formVersion, readGeneration);
  requests.length = 0; focused.length = 0;
}
async function write(reply = DRAFT) {
  answer = json(reply); $("compared-tick").checked = true; $("write-button").fire("click"); await settle();
}
function type(id, text) { $(id).value = text; $(id).fire("input"); }
async function copy(id) { $(id + "-copy").fire("click"); await settle(); return $(id + "-copied").textContent; }
const shown = (...ids) => ids.map(id => !$(id).hidden);
// A browser starts with the text of the page in these two boxes.
for (const [id, text] of Object.entries(OWN_TEXT)) { $(id).defaultValue = $(id).value = text; }
$("own-message").open = false;
function open(id, isOpen = true) { $(id).open = isOpen; $(id).fire("toggle"); }
"""


@pytest.fixture(scope="module")
def run_page(html, script, tmp_path_factory):  # noqa: F811 (fixtures)
    """run_page(js) runs the page's whole script with the stand-in page, then js."""
    node = node_or_skip()
    hidden = re.findall(r'<[^>]*\bid="([^"]+)"[^>]*\shidden[\s>]', html)
    assert {"ask-ke", "draft", "may-go-up", "many-points"} <= set(hidden)
    assert {"own-message", "where-to-send"} <= set(hidden)
    values = "\n".join([
        f"const OWN_TEXT = {json.dumps({'own-subject': OWN_SUBJECT, 'own-body': OWN_BODY})};",
        f"const HIDDEN_IDS = {json.dumps(hidden)}, GOOD_BILL = null;",
        f"const BILLS = {json.dumps(BILLS)};",
        f"const REPLIES = {json.dumps({name: check_reply(bill) for name, bill in BILLS.items()})};",
        f"const DRAFT = {json.dumps(complaint_reply(ONE_POINT))};",
    ])
    path = tmp_path_factory.mktemp("node_f5_page") / "f5_page.js"

    def run(js: str):
        path.write_text("(async function () {" + "\n".join((values, STAND_IN, script, ACTIONS, js))
                        + "\n})().then(result => console.log(JSON.stringify(result)));",
                        encoding="utf-8")
        finished = subprocess.run([node, str(path)], capture_output=True, text=True,
                                  encoding="utf-8", timeout=60)
        assert finished.returncode == 0, finished.stderr
        return json.loads(finished.stdout)

    return run


def tag_of(html: str, element_id: str) -> str:  # noqa: F811
    """The opening tag of an element: tag_of(html, "draft-body") -> '<textarea id=...>'."""
    return re.search(rf'<[^>]*\bid="{element_id}"[^>]*>', html)[0]


# --- words and order ---


def test_the_page_shows_every_legal_line_of_block_1(html, script):  # noqa: F811
    for line in (AGAIN, COMPARED, FILL_IN, ONLY_FLAGGED, MAY_GO_UP, MANY_POINTS_TEXT):
        assert f">{line}<" in section(html, 4), line
    for line in (COPIED, COPIED_REMINDER, COPIED_NOT):
        assert f'"{line}"' in script, line
    assert (COPIED_REMINDER, COPIED_NOT) == (REMINDER, COPY_YOURSELF)
    assert len(LEGAL_LINES) == 18


def test_block_1_has_its_parts_in_order(html):  # noqa: F811
    block = html.split('<section id="ask-ke" hidden>', 1)[1].split("\n    </section>", 1)[0]
    # It says that the numbers are sent again BEFORE the tick box.
    parts = ["<h3>Ask K-Electric about it</h3>", AGAIN, 'id="compared-tick"', COMPARED,
             'id="ask-message"', ">Write my message</button>", 'id="draft-heading"', MAY_GO_UP,
             MANY_POINTS_TEXT, FILL_IN, ONLY_FLAGGED, 'id="draft-subject"', ">Copy subject<",
             'id="draft-body"', ">Copy message<"]
    places = [block.index(part) for part in parts]
    assert places == sorted(places)
    assert "checked" not in tag_of(html, "compared-tick")


def test_the_block_is_not_part_of_the_report(html):  # noqa: F811
    assert '<section id="report" hidden></section>' in html


# --- B1: only when something is worth checking ---


@pytest.mark.parametrize("name, visible", [
    ("worth_checking", True), ("ok", False), ("incomplete", False), ("refused", False)])
def test_block_1_is_only_shown_when_something_is_worth_checking(run_page, name, visible):
    expected = {"refused": "refused"}.get(name, name)
    assert run_page(f"""await result("{name}");
        return [$("report").dataset.status, currentStep, $("report").hidden, ...shown("ask-ke")];""") == [
        expected, 4, False, visible]


def test_the_block_goes_away_with_the_report(run_page):
    # After an edit in step 3 the report is hidden, and with it everything of block 1.
    assert run_page("""await result("worth_checking"); await write();
        const before = shown("report", "ask-ke", "draft");
        $("fix-button").fire("click");
        billForm.fire("input");
        return [before, shown("report", "ask-ke", "draft"), $("draft-body").value, $("draft-subject").value,
                $("compared-tick").checked, $("check-message").textContent];""") == [
        [True, True, True], [False, False, False], "", "", False, "You changed a number. Check again."]


# --- B2: the tick ---


def test_without_the_tick_nothing_is_sent(run_page):
    assert run_page("""await result("worth_checking");
        $("write-button").fire("click"); await settle();
        return [requests.length, $("ask-message").textContent, ...shown("draft", "ask-start")];""") == [
        0, TICK_NEEDED, False, True]


def test_the_tick_is_needed_again_for_the_next_result(run_page):
    assert run_page("""await result("worth_checking"); await write(); await result("worth_checking");
        const ticked = $("compared-tick").checked;
        $("write-button").fire("click"); await settle();
        return [ticked, requests.length, ...shown("draft", "ask-start")];""") == [
        False, 0, False, True]


# --- B3: the request ---


def test_the_message_is_asked_for_with_the_numbers_of_the_shown_result(run_page):
    requests = run_page("""await result("worth_checking");
        // Whatever stands in the form now, the shown bill is sent.
        await write(); return requests;""")
    assert len(requests) == 1
    url, body = requests[0]
    assert url == COMPLAINT_URL
    assert json.loads(body) == {"document_type": "ke_bill", "bill": ONE_POINT}


def test_one_request_per_click(run_page):
    assert run_page("""await result("worth_checking");
        $("compared-tick").checked = true;
        let release; answer = () => new Promise(done => { release = done; });
        $("write-button").fire("click"); $("write-button").fire("click"); await settle();
        const waiting = [$("write-button").disabled, $("ask-message").textContent];
        release(await json(DRAFT)()); await settle();
        return [requests.length, waiting, ...shown("draft")];""") == [
        1, [True, "Writing your message..."], True]


@pytest.mark.parametrize("meanwhile", [
    '$("fix-button").fire("click");',                                       # left step 4
    '$("fix-button").fire("click"); billForm.fire("input");',               # changed a number
    '$("another-button").fire("click");',                                   # another bill
    'await result("ok");',                                                  # another result is shown
    'await result("worth_checking");',                                      # the same kind of result
], ids=["left step 4", "number changed", "another bill", "other result", "new result"])
def test_a_late_reply_is_dropped(run_page, meanwhile):
    assert run_page(f"""await result("worth_checking");
        $("compared-tick").checked = true;
        let release; answer = () => new Promise(done => {{ release = done; }});
        $("write-button").fire("click"); await settle();
        {meanwhile}
        release(await json(DRAFT)()); await settle();
        return [...shown("draft"), $("draft-subject").value, $("draft-body").value];""") == [False, "", ""]


def test_a_hung_request_does_not_block_the_next_bill(run_page):
    assert run_page("""await result("worth_checking");
        $("compared-tick").checked = true;
        answer = () => new Promise(() => {});
        $("write-button").fire("click"); await settle();
        await result("worth_checking");
        const free = !$("write-button").disabled;
        await write();
        return [free, ...shown("draft")];""") == [True, True]


@pytest.mark.parametrize("answer, sentence", [
    ("async () => { throw new Error('offline'); }",
     "The message could not be written. Please check your connection and try again."),
    ('json({error: {code: "internal_error", message: "Something went wrong on our side."}}, 500)',
     "Something went wrong on our side."),
    ("async () => ({ok: false, status: 504, json: async () => { throw new Error('no JSON'); }})",
     "Something went wrong. Please try again."),
    ("async () => ({ok: true, status: 200, json: async () => { throw new Error('no JSON'); }})",
     "Something went wrong. Please try again."),
], ids=["offline", "server error", "platform error", "not JSON"])
def test_after_a_failed_call_the_button_works_again(run_page, answer, sentence):
    assert run_page(f"""await result("worth_checking");
        $("compared-tick").checked = true; answer = {answer};
        $("write-button").fire("click"); await settle();
        const failed = [$("ask-message").textContent, $("write-button").disabled, ...shown("draft", "ask-start")];
        await write();
        return [failed, requests.length, ...shown("draft")];""") == [
        [sentence, False, False, True], 2, True]


@pytest.mark.parametrize("reply", [
    check_reply(REFUSED),
    complaint_reply(OK_BILL),
], ids=["refused", "nothing_flagged"])
def test_another_reply_is_shown_as_plain_text_without_boxes(run_page, reply):
    assert reply["status"] in ("refused", "nothing_flagged")
    assert run_page(f"""await result("worth_checking"); await write({json.dumps(reply)});
        return [$("ask-message").textContent, $("draft-body").value, $("write-button").disabled,
                ...shown("draft", "ask-start")];""") == [reply["message"], "", False, False, True]


# --- B4, B6, B7: the message is shown ---


def test_the_message_stands_in_two_boxes_and_the_focus_moves_to_its_heading(run_page):
    draft = complaint_reply(ONE_POINT)
    assert run_page("""await result("worth_checking"); await write();
        return [$("draft-subject").value, $("draft-body").value, focused, $("ask-message").textContent,
                ...shown("draft", "ask-start", "may-go-up", "many-points")];""") == [
        draft["subject"], draft["body"], ["draft-heading"], "", True, False, False, False]


def test_a_second_message_cannot_overwrite_typed_text(run_page):
    # The button is inside the part that is hidden once the message is there.
    assert run_page("""await result("worth_checking"); await write(); type("draft-body", "My own words");
        return [$("draft-body").value, ...shown("ask-start")];""") == ["My own words", False]


@pytest.mark.parametrize("points, may_go_up, visible", [
    (1, True, [True, False]), (4, False, [False, False]), (5, False, [False, True]),
    (9, True, [True, True])])
def test_the_two_warnings(run_page, points, may_go_up, visible):
    reply = {**complaint_reply(ONE_POINT), "points": points, "may_go_up": may_go_up}
    assert run_page(f"""await result("worth_checking"); await write({json.dumps(reply)});
        return shown("may-go-up", "many-points");""") == visible


def test_the_warnings_do_not_stay_for_the_next_message(run_page):
    reply = {**complaint_reply(ONE_POINT), "points": 9, "may_go_up": True}
    assert run_page(f"""await result("worth_checking"); await write({json.dumps(reply)});
        await result("worth_checking"); await write();
        return shown("may-go-up", "many-points");""") == [False, False]


def test_the_page_knows_the_three_replies_of_the_api(script):  # noqa: F811
    assert ComplaintDraft.model_fields["status"].annotation.__args__ == ("draft",)
    assert NothingFlagged.model_fields["status"].annotation.__args__ == ("nothing_flagged",)
    assert 'reply.status === "draft"' in script
    assert f'const COMPLAINT_URL = "{COMPLAINT_URL}";' in script


# --- B5: what is typed never leaves the browser ---


@pytest.mark.parametrize("box", MESSAGE_BOXES)
def test_a_message_box_has_no_name_and_is_in_no_form(html, box):  # noqa: F811
    tag = tag_of(html, box)
    assert "name=" not in tag
    for wanted in ('autocomplete="off"', 'spellcheck="false"', 'writingsuggestions="false"'):
        assert wanted in tag
    form = html.split('<form id="bill-form"', 1)[1].split("</form>", 1)[0]
    assert box not in form
    assert html.count("<form") == 1
    assert re.search(rf'<label for="{box}">\w+</label>', html)


def test_only_the_copy_button_reads_a_message_box(script):  # noqa: F811
    names = "draftSubject|draftBody|ownSubject|ownBody"
    uses = re.findall(rf"^.*\b(?:{names})\b.*$", script, flags=re.MULTILINE)
    # Found, emptied and filled; never on the right side of anything.
    allowed = re.compile(rf'^\s*(const ({names}) = document\.getElementById\("[a-z-]+"\);'
                         rf'|({names})\.value = (""|reply\.(subject|body)|\3\.defaultValue);)$')
    assert uses and all(allowed.match(line) for line in uses)
    # The one function that reads a box gives its text only to the clipboard.
    copy_box = function_body(script, "async function copyBox(")
    assert script.count("box.value") == 1 and "const text = box.value;" in copy_box
    assert re.findall(r"\w+\([^()]*\btext\b[^()]*\)", copy_box) == [
        "writeText(text)", "copyWords(copied, text)"]


def test_typed_text_is_in_no_request(run_page):
    requests = run_page("""await result("worth_checking"); requests.length = 0;
        await write();
        type("draft-subject", "TYPED-NAME-1"); type("draft-body", "TYPED-NAME-2");
        await copy("draft-subject"); await copy("draft-body");
        $("fix-button").fire("click"); billForm.fire("input");
        await result("worth_checking"); await write();
        return requests;""")
    assert requests and all("TYPED-NAME" not in str(request) for request in requests)


# --- B8: copying ---


def test_the_words_after_copying(run_helpers):  # noqa: F811
    assert run_helpers("""return [
        copyWords(true, "All filled in"), copyWords(true, "Phone: [your phone number]"),
        copyWords(true, "bill for [bill month]"), copyWords(true, "[describe your problem"),
        copyWords(true, "a [note] of mine"), copyWords(false, "[your name]"), copyWords(undefined, "x")];
        """) == [COPIED, REMINDER, REMINDER, REMINDER, COPIED, COPY_YOURSELF, COPY_YOURSELF]


def test_many_points_starts_at_five(run_helpers):  # noqa: F811
    assert run_helpers("return [MANY_POINTS, isManyPoints(4), isManyPoints(5), isManyPoints(6)];") == [
        5, False, True, True]


def test_copying_takes_what_is_in_the_box_now(run_page):
    assert run_page("""await result("worth_checking"); await write();
        const first = await copy("draft-body");
        type("draft-body", "Typed by me"); type("draft-subject", "My subject");
        const second = await copy("draft-body"), third = await copy("draft-subject");
        return [first, second, third, clipboard.slice(1), selected];""") == [
        REMINDER, COPIED, COPIED, ["Typed by me", "My subject"], []]


@pytest.mark.parametrize("no_clipboard", [
    'navigator.clipboard.writeText = async () => { throw new Error("NotAllowedError"); };',
    "delete navigator.clipboard;",
], ids=["refused", "no clipboard"])
def test_when_copying_fails_the_text_is_marked_and_copied_is_never_said(run_page, no_clipboard):
    assert run_page(f"""await result("worth_checking"); await write(); focused.length = 0;
        {no_clipboard}
        return [await copy("draft-body"), await copy("draft-subject"), focused, selected, clipboard];""") == [
        COPY_YOURSELF, COPY_YOURSELF, ["draft-body", "draft-subject"], ["draft-body", "draft-subject"], []]


def test_copied_is_said_only_after_the_browser_confirmed_it(run_page):
    assert run_page("""await result("worth_checking"); await write();
        let confirm; navigator.clipboard.writeText = () => new Promise(done => { confirm = done; });
        const before = await copy("draft-body");
        confirm(); await settle();
        return [before, $("draft-body-copied").textContent];""") == ["", REMINDER]


def test_copied_goes_away_after_an_edit(run_page):
    assert run_page("""await result("worth_checking"); await write(); await copy("draft-body");
        type("draft-body", "Changed");
        const edited = $("draft-body-copied").textContent;
        // An edit while the browser still copies: the clipboard has the older text.
        let confirm; navigator.clipboard.writeText = () => new Promise(done => { confirm = done; });
        await copy("draft-body"); type("draft-body", "Changed again"); confirm(); await settle();
        return [edited, $("draft-body-copied").textContent];""") == ["", ""]


def test_only_the_box_copied_last_says_copied(run_page):
    assert run_page("""await result("worth_checking"); await write();
        await copy("draft-subject"); await copy("draft-body");
        return [$("draft-subject-copied").textContent, $("draft-body-copied").textContent];""") == ["", REMINDER]


# --- B9: block 2, the general message ---


def test_block_2_is_closed_and_holds_the_text_of_legal_text(html):  # noqa: F811
    block = html.split('<details id="own-message" hidden>', 1)[1].split("</details>", 1)[0]
    parts = ["<summary>My problem is something else</summary>", f"<p>{CANT_SEE}</p>",
             f"<p>{FILL_IN}</p>", 'id="own-subject"', ">Copy subject<", 'id="own-body"',
             ">Copy message<"]
    places = [block.index(part) for part in parts]
    assert places == sorted(places)
    assert f'value="{OWN_SUBJECT}"' in tag_of(html, "own-subject")
    assert f'Subject: "{OWN_SUBJECT}"' in legal_part()
    # A browser leaves out the line break right after <textarea>.
    assert block.split('id="own-body"', 1)[1].split(">\n", 1)[1].split("</textarea>", 1)[0] == OWN_BODY
    assert OWN_BODY.startswith("Dear K-Electric Customer Care,\n\n")
    assert 'type="checkbox"' not in block


@pytest.mark.parametrize("name, visible", [
    ("ok", True), ("incomplete", True), ("worth_checking", True), ("refused", False)])
def test_block_2_is_under_every_report_but_not_under_a_refusal(run_page, name, visible):
    assert run_page(f"""await result("{name}"); return shown("own-message");""") == [visible]


def test_block_2_does_not_stay_under_a_refusal(run_page):
    # Open and with typed text, then a refused bill: block and contacts go away.
    assert run_page("""await result("ok"); open("own-message"); type("own-body", "My words");
        const before = shown("own-message", "where-to-send");
        await result("refused");
        return [before, shown("own-message", "where-to-send", "ask-ke")];""") == [
        [True, True], [False, False, False]]


def test_block_2_makes_no_request(run_page):
    assert run_page("""await result("ok");
        open("own-message"); type("own-subject", "TYPED-1"); type("own-body", "TYPED-2");
        await copy("own-subject"); await copy("own-body"); open("own-message", false);
        return [requests, clipboard];""") == [[], ["TYPED-1", "TYPED-2"]]


def test_typing_in_block_2_never_changes_block_1(run_page):
    draft = complaint_reply(ONE_POINT)
    assert run_page("""await result("worth_checking"); await write();
        type("own-subject", "Mine"); type("own-body", "My words");
        return [$("draft-subject").value, $("draft-body").value];""") == [draft["subject"], draft["body"]]


def test_the_own_text_stays_after_fix_a_number_and_a_new_check(run_page):
    assert run_page("""await result("ok"); open("own-message");
        type("own-subject", "Mine"); type("own-body", "My words");
        $("fix-button").fire("click"); billForm.fire("input");
        await result("worth_checking");
        return [$("own-subject").value, $("own-body").value, ...shown("own-message")];""") == [
        "Mine", "My words", True]


def test_another_bill_resets_the_own_text(run_page):
    assert run_page("""await result("ok"); open("own-message");
        type("own-subject", "Mine"); type("own-body", "My words");
        $("another-button").fire("click");
        return [$("own-subject").value, $("own-body").value, $("own-message").open,
                ...shown("own-message", "where-to-send")];""") == [
        OWN_SUBJECT, OWN_BODY, False, False, False]


def test_only_check_another_bill_resets_the_own_text(script):  # noqa: F811
    # Reading a new photo keeps it (decided 27 Dec 2026).
    assert script.count("resetOwnMessage(") == 2
    assert "resetOwnMessage();" in function_body(script, "function forgetBill(")
    assert script.count("forgetBill();") == 1


@pytest.mark.parametrize("box", BLOCK_2_BOXES)
def test_block_2_copies_with_the_same_words(run_page, box):
    assert run_page(f"""await result("ok");
        const first = await copy("{box}"); type("{box}", "Filled in");
        const second = await copy("{box}");
        navigator.clipboard.writeText = async () => {{ throw new Error("no"); }};
        return [first, second, await copy("{box}"), selected, clipboard];""") == [
        REMINDER, COPIED, COPY_YOURSELF, [box], [{"own-subject": OWN_SUBJECT, "own-body": OWN_BODY}[box],
                                                "Filled in"]]


# --- B10: where to send it ---


def test_where_to_send_it_stands_exactly_once(html, page):  # noqa: F811
    assert page.count("Where to send it") == 1 + page.count('// "Where to send it"')
    block = html.split('<section id="where-to-send" hidden>', 1)[1].split("</section>", 1)[0]
    shown = re.findall(r"<(?:p|li)[^>]*>([^<]+)</(?:p|li)>", block)
    assert shown == CONTACT_LINES
    assert len(shown) == 8
    assert "<a" not in block and "href" not in block and "mailto:" not in page


@pytest.mark.parametrize("steps, visible", [
    ('await result("worth_checking");', False),
    ('await result("worth_checking"); await write();', True),
    ('await result("ok");', False),
    ('await result("ok"); open("own-message");', True),
    ('await result("ok"); open("own-message"); open("own-message", false);', False),
    ('await result("worth_checking"); await write(); open("own-message"); open("own-message", false);', True),
    ('await result("ok"); open("own-message"); await result("incomplete");', True),
    ('await result("ok"); open("own-message"); billForm.fire("input");', False),
], ids=["no message yet", "message shown", "block 2 closed", "block 2 open", "closed again",
        "message shown, block 2 closed", "still open after a new check", "report gone"])
def test_the_contacts_show_with_a_message_to_send(run_page, steps, visible):
    assert run_page(steps + 'return shown("where-to-send");') == [visible]


# --- B11: look ---


def test_the_message_box_is_tall_and_never_wider_than_the_screen(page, html):  # noqa: F811
    style = page.split("<style>", 1)[1].split("</style>", 1)[0]
    boxes = re.search(r'\[data-role="message-box"\] input, \[data-role="message-box"\] textarea \{([^}]*)\}',
                      style)[1]
    assert "width: 100%;" in boxes and "min-height: 44px;" in boxes
    assert "field-sizing: content; min-height: 16rem;" in style
    assert 'rows="24"' in tag_of(html, "draft-body")
