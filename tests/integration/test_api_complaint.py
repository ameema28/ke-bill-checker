"""Integration tests for POST /api/v1/bills/complaint (F5), through the whole app.

No AI and no database, as in test_api_check.py: asking for them fails the
test. The sentences themselves are tested in tests/unit/test_complaint.py.
AC numbers refer to docs/REQUIREMENTS.md, section F5.
"""
import asyncio
import json
import logging

import pytest

from app.core.limits import RequestSizeLimitMiddleware
from app.core.paths import CHECK_PATH, COMPLAINT_PATH
from tests.fakes import golden_case
from tests.integration.test_api_check import (  # noqa: F401 (client, real_client are fixtures)
    clean_text_with,
    client,
    invented_bill,
    message_of,
    real_client,
)
from tests.integration.test_api_f1 import MAX_BYTES, assert_error, run_gate_alone


def ask(client, document_type="ke_bill", bill=None, path=COMPLAINT_PATH):
    return client.post(path, json={"document_type": document_type, "bill": bill})


def ask_raw(client, text: str, path=COMPLAINT_PATH):
    return client.post(path, content=text.encode(), headers={"content-type": "application/json"})


# --- AC A2: the three replies ---


def test_a_flagged_bill_gets_a_draft(real_client):
    response = ask(real_client, bill=golden_case("dev-09")["bill"])

    assert response.status_code == 200
    reply = response.json()
    assert set(reply) == {"status", "subject", "body", "points", "may_go_up"}
    assert reply["status"] == "draft"
    assert reply["subject"] == "Question about my electricity bill for October 2026"
    assert reply["body"].startswith("Dear K-Electric Customer Care,\n\nI am writing")
    assert "The official rate is Rs 33.10.\n\n" in reply["body"]
    assert reply["body"].endswith("\nPhone: [your phone number]")
    assert (reply["points"], reply["may_go_up"]) == (1, False)


def test_a_bill_below_the_official_rates_may_go_up(client):
    bill = invented_bill()
    bill["charge_rows"][1].update(rate=18, amount=3600)

    reply = ask(client, bill=bill).json()

    assert reply["status"] == "draft"
    assert reply["may_go_up"] is True


def test_a_clean_bill_has_nothing_to_ask(client):
    response = ask(client, bill=invented_bill())

    assert response.status_code == 200
    assert response.json() == {
        "status": "nothing_flagged",
        "message": "Our checks flagged nothing on this bill, so there is nothing to ask about.",
    }


def test_an_incomplete_bill_has_nothing_to_ask(client):
    # Nothing is flagged, but one check could not run.
    reply = ask(client, bill=invented_bill(bill_charge_mode=None)).json()

    assert reply["status"] == "nothing_flagged"


@pytest.mark.parametrize("document_type, change, reason", [
    ("not_a_bill", None, "not_a_bill"),
    ("other_bill", None, "not_ke"),
    ("ke_bill", {"no_of_months": 2}, "multi_month"),
    ("ke_bill", {"meter_rows": [{"register_name": "Energy - Peak"}]}, "tou"),
])
def test_a_refusal_is_the_same_as_for_check(client, document_type, change, reason):
    # The charge mode is wrong too, so without the refusal there would be a draft.
    bill = None if change is None else invented_bill(bill_charge_mode="AVG", **change)

    response = ask(client, document_type, bill)

    assert response.status_code == 200
    assert response.json()["status"] == "refused"
    assert response.json()["reason"] == reason
    assert response.json() == ask(client, document_type, bill, path=CHECK_PATH).json()


# --- AC A1: the same 422 answers as /check ---


@pytest.mark.parametrize("text", [
    '{"document_type": "ke_bill", "bill": null}',
    '{"document_type": "ke_bill", "bill": {',
    "[]",
    "{}",
    clean_text_with("electricity_charges", "NaN"),
    clean_text_with("electricity_charges", "1e300"),
    clean_text_with("electricity_charges", '"many"'),
    clean_text_with("bill_month", '"October 2026"'),
], ids=["no figures", "broken JSON", "not an object", "empty", "NaN", "far too large", "text",
        "month"])
def test_a_wrong_request_gets_the_same_422_as_check(client, text):
    response = ask_raw(client, text)

    assert_error(response, 422, "invalid_request")
    assert response.json() == ask_raw(client, text, path=CHECK_PATH).json()
    assert "file" not in message_of(response).lower()


def test_an_unsafe_number_is_refused_before_a_refusal(client):
    # Same order as /check: the number is wrong AND the bill covers two months.
    bill = invented_bill(no_of_months=2, electricity_charges=2_000_000_000)

    assert_error(ask(client, bill=bill), 422, "invalid_request")


# --- AC A3: nobody can send a finding ---


@pytest.mark.parametrize("name, value", [
    ("checks", [{"id": "A2", "status": "warn"}]),
    ("findings", ["MADE-UP-FINDING"]),
    ("report", {"overall": "worth_checking"}),
    ("points", 3),
])
def test_a_finding_sent_by_the_caller_is_refused(client, name, value):
    payload = {"document_type": "ke_bill", "bill": invented_bill(), name: value}

    response = client.post(COMPLAINT_PATH, json=payload)

    assert_error(response, 422, "invalid_request")
    assert message_of(response) == "The request has a field we do not accept."
    assert "MADE-UP-FINDING" not in response.text


# --- AC A3: the size gate ---


def test_over_64_kb_is_refused_without_reading_the_body():
    sent_messages = run_gate_alone(COMPLAINT_PATH, [(b"content-length", b"65537")])

    assert sent_messages[0]["status"] == 413
    assert b'"request_too_large"' in sent_messages[1]["body"]
    assert b"The limit is 64 KB." in sent_messages[1]["body"]


def test_no_content_length_is_refused_without_reading_the_body():
    sent_messages = run_gate_alone(COMPLAINT_PATH, [])

    assert sent_messages[0]["status"] == 411
    assert b'"length_required"' in sent_messages[1]["body"]


def test_exactly_64_kb_passes_the_gate():
    reached = []

    async def app(scope, receive, send):
        reached.append(scope["path"])

    middleware = RequestSizeLimitMiddleware(app, MAX_BYTES)
    scope = {"type": "http", "method": "POST", "path": COMPLAINT_PATH,
             "headers": [(b"content-length", b"65536")]}
    asyncio.run(middleware(scope, None, None))

    assert reached == [COMPLAINT_PATH]


def test_over_64_kb_through_the_whole_app(client):
    assert_error(ask_raw(client, " " * 65_537), 413, "request_too_large")


# --- AC A13: the log ---


def test_logs_hold_no_bill_value_and_no_message_text(client, caplog):
    caplog.set_level(logging.DEBUG)  # everything, from every library
    bill = invented_bill(bill_charge_mode="PRIVATE-MODE-Z")
    bill["charge_rows"][1].update(label="PRIVATE-LABEL-Q7", amount=98765.43, rate=19.8765)
    bad = invented_bill()
    bad["secret_field_name"] = "PRIVATE-VALUE-88"

    good_reply = ask(client, bill=bill)
    bad_reply = ask(client, bill=bad)

    draft = good_reply.json()
    assert draft["status"] == "draft"
    assert "PRIVATE-LABEL-Q7" in draft["body"] and "19.8765" in draft["body"]
    assert bad_reply.status_code == 422
    for private in ["PRIVATE-LABEL-Q7", "PRIVATE-MODE-Z", "98765.43", "98,765.43", "19.8765",
                    "secret_field_name", "PRIVATE-VALUE-88", "January 2026", "Jan-26",
                    "K-Electric Customer Care", "Question about my", "your name", "6040.0"]:
        assert private not in caplog.text, private
    assert f"path={COMPLAINT_PATH} status=200" in caplog.text
    assert f"path={COMPLAINT_PATH} status=422" in caplog.text


def test_the_route_is_listed_in_the_api_description(client):
    operation = client.get("/openapi.json").json()["paths"][COMPLAINT_PATH]["post"]

    schema = json.dumps(operation["responses"]["200"])
    assert all(name in schema for name in ("ComplaintDraft", "NothingFlagged", "CheckRefusal"))
