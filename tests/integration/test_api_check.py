"""Integration tests for POST /api/v1/bills/check (F3), through the whole app.

No AI and no database: the app is built without keys or DATABASE_URL, and
the AI and log-store dependencies are replaced by functions that fail the
test if anything asks for them. Bodies with NaN or Infinity are sent as raw
JSON text, because httpx refuses to encode them.

AC numbers refer to docs/REQUIREMENTS.md, section F3.
"""
import copy
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.api.bills import get_log_store, get_providers, get_tariffs
from app.core.config import Settings
from app.core.limits import CHECK_PATH, UPLOAD_PATH
from app.main import create_app
from tests.fakes import golden_case, made_up_tariffs
from tests.integration.test_api_f1 import assert_error
from tests.unit.test_checks import CLEAN

SETTINGS = Settings(GEMINI_API_KEY=None, ANTHROPIC_API_KEY=None, DATABASE_URL=None)


def must_not_be_used():
    raise AssertionError("/check must not use the AI or the request log")


@pytest.fixture
def client():
    """The app with the made-up tariff (round numbers), which the invented bill passes."""
    app = create_app(SETTINGS)
    app.dependency_overrides[get_providers] = must_not_be_used
    app.dependency_overrides[get_log_store] = must_not_be_used
    app.dependency_overrides[get_tariffs] = made_up_tariffs
    return TestClient(app)


@pytest.fixture
def real_client():
    """The app exactly as deployed: the real tariff file, loaded at start-up."""
    app = create_app(SETTINGS)
    app.dependency_overrides[get_providers] = must_not_be_used
    app.dependency_overrides[get_log_store] = must_not_be_used
    return TestClient(app)


def invented_bill(**changes):
    bill = copy.deepcopy(CLEAN)
    bill.update(changes)
    return bill


def send(client, document_type="ke_bill", bill=None):
    return client.post(CHECK_PATH, json={"document_type": document_type, "bill": bill})


def send_raw(client, text: str):
    return client.post(CHECK_PATH, content=text.encode(),
                       headers={"content-type": "application/json"})


def message_of(response) -> str:
    return response.json()["error"]["message"]


# --- AC1, AC3: a report ---


def test_clean_bill_gets_an_ok_report(client):
    response = send(client, bill=invented_bill())

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "overall", "summary", "checks", "tariff", "comparison"}
    assert body["status"] == "report"
    assert body["overall"] == "ok"
    assert [check["id"] for check in body["checks"]] == ["A1", "A2", "A3", "A4", "A5", "R1", "R2",
                                                         "M1", "M2"]
    assert body["tariff"] == {"id": "TEST-ROUND-NUMBERS", "source_title": "Made-up tariff for tests",
                              "source_url": "https://example.org/made-up-tariff.pdf",
                              "rules_as_of": "2026-01-01", "category": "unprotected"}
    assert body["comparison"] == {
        "fixed": {"charged": 400.0, "expected": 400.0, "difference": 0.0},
        "variable": {"charged": 4000.0, "expected": 4000.0, "difference": 0.0},
        "total": {"charged": 4400.0, "expected": 4400.0, "difference": 0.0},
        "tax_estimate": None,
    }
    for check in body["checks"]:
        assert set(check) == {"id", "title", "status", "message", "parts"}
        for part in check["parts"]:
            assert set(part) == {"label", "status", "printed", "expected", "difference"}


def test_golden_dev_01_through_the_api(real_client):
    response = send(real_client, bill=golden_case("dev-01")["bill"])

    assert response.status_code == 200
    body = response.json()
    assert body["overall"] == "ok"
    assert body["summary"] == "All 9 checks agree."
    assert body["tariff"]["id"] == "SRO-279-2026-AnnexC"
    assert body["tariff"]["source_url"].startswith("https://")
    assert body["comparison"]["total"]["difference"] == 0.0


def test_golden_dev_09_gets_the_comparison_and_the_estimate(real_client):
    body = send(real_client, bill=golden_case("dev-09")["bill"]).json()

    statuses = {check["id"]: check["status"] for check in body["checks"]}
    assert (statuses["R1"], statuses["R2"]) == ("warn", "ok")
    assert body["comparison"]["total"] == {"charged": 9465.0, "expected": 8625.0,
                                           "difference": 840.0}
    assert body["comparison"]["tax_estimate"] == 163.8


def test_a_month_without_rate_rules_gets_cant_check(real_client):
    bill = golden_case("dev-01")["bill"] | {"bill_month": "Jan-27"}

    body = send(real_client, bill=bill).json()

    rate_checks = [check for check in body["checks"] if check["id"] in ("R1", "R2")]
    assert [check["status"] for check in rate_checks] == ["cant_check", "cant_check"]
    assert all(check["message"] == "Rate rules for this bill month are not loaded."
               for check in rate_checks)
    assert body["overall"] == "incomplete"
    assert body["tariff"] is None and body["comparison"] is None


def test_a_warning_reaches_the_reply_with_its_numbers(client):
    bill = invented_bill()
    bill["charge_rows"][1]["amount"] = 4500.0

    body = send(client, bill=bill).json()

    a2 = body["checks"][1]
    assert body["overall"] == "worth_checking"
    assert a2["status"] == "warn"
    part = a2["parts"][1]
    assert (part["label"], part["printed"], part["expected"], part["difference"]) == (
        "Variable Upto 200 Units", 4500.0, 4000.0, 500.0)


def test_a_missing_number_reaches_the_reply_as_null(client):
    body = send(client, bill=invented_bill(bill_charge_mode=None)).json()

    assert body["overall"] == "incomplete"
    m1 = next(check for check in body["checks"] if check["id"] == "M1")
    assert m1["status"] == "cant_check"


# --- AC2: refusals ---


@pytest.mark.parametrize(
    "document_type, bill, reason",
    [
        ("not_a_bill", None, "not_a_bill"),
        ("other_bill", None, "not_ke"),
        ("ke_bill", golden_case("dev-12")["bill"], "tou"),
        ("ke_bill", golden_case("dev-15")["bill"], "multi_month"),
    ],
    ids=["not_a_bill", "not_ke", "tou", "multi_month"],
)
def test_refusals_come_back_as_200_without_checks(client, document_type, bill, reason):
    response = send(client, document_type, bill)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"status", "reason", "message"}
    assert (body["status"], body["reason"]) == ("refused", reason)


def test_ke_bill_without_figures_returns_422(client):
    response = send(client, "ke_bill", None)

    assert_error(response, 422, "invalid_request")
    assert "Bill is missing" in message_of(response)


# --- AC9: the server validates again ---


def clean_text_with(field: str, raw_value: str) -> str:
    """The clean bill as JSON text, with one top-level field written as raw text."""
    bill = invented_bill(**{field: 123456.78})
    text = json.dumps({"document_type": "ke_bill", "bill": bill})
    return text.replace("123456.78", raw_value)


@pytest.mark.parametrize(
    "raw_value",
    ['"NaN"', "NaN", "Infinity", "-Infinity", '"Infinity"', "1e300", "-1e300", "1e400"],
    ids=["nan-as-text", "nan-token", "infinity", "minus-infinity", "infinity-as-text",
         "1e300", "minus-1e300", "1e400"],
)
def test_unusable_numbers_return_422_naming_the_field(client, raw_value):
    response = send_raw(client, clean_text_with("electricity_charges", raw_value))

    assert_error(response, 422, "invalid_request")
    message = message_of(response)
    assert message.startswith("Electricity Charges")
    assert raw_value.strip('"').lower() not in message.lower()


def test_nan_inside_a_row_names_the_row(client):
    bill = invented_bill()
    bill["charge_rows"][1]["rate"] = float("nan")
    text = json.dumps({"document_type": "ke_bill", "bill": bill})  # writes the NaN token

    response = send_raw(client, text)

    assert_error(response, 422, "invalid_request")
    assert message_of(response).startswith("Charges, row 2: rate")


def test_wrong_type_names_the_field_but_not_the_value(client):
    bill = invented_bill()
    bill["charge_rows"][1]["rate"] = "PRIVATE-WORDS-11"

    response = send(client, bill=bill)

    assert_error(response, 422, "invalid_request")
    assert message_of(response) == "Charges, row 2: rate is not valid. Please correct it and try again."
    assert "PRIVATE-WORDS-11" not in response.text


def test_bill_month_in_another_format_says_how_to_write_it(client):
    response = send(client, bill=invented_bill(bill_month="Sept 2026"))

    assert_error(response, 422, "invalid_request")
    assert message_of(response) == "Bill month is not valid. Please write it like Sep-26."


def test_usage_month_in_another_format_says_how_to_write_it(client):
    bill = invented_bill(usage_history=[{"month": "Jan-26", "units": 100},
                                        {"month": "02/2026", "units": 120}])

    response = send(client, bill=bill)

    assert_error(response, 422, "invalid_request")
    assert message_of(response) == (
        "Usage history, row 2: month is not valid. Please write it like Sep-26.")
    assert "02/2026" not in response.text


def test_number_with_commas_is_a_wrong_type(client):
    # The page removes commas before sending; the API does not guess.
    response = send(client, bill=invented_bill(current_month_total="6,040.00"))

    assert_error(response, 422, "invalid_request")
    assert "6,040.00" not in response.text


@pytest.mark.parametrize(
    "place",
    ["top", "bill", "row"],
)
def test_an_extra_field_is_refused_without_repeating_its_name_or_value(client, place):
    payload = {"document_type": "ke_bill", "bill": invented_bill()}
    target = {"top": payload, "bill": payload["bill"], "row": payload["bill"]["tax_rows"][2]}[place]
    target["cnic_number"] = "PRIVATE-CNIC-42101"

    response = client.post(CHECK_PATH, json=payload)

    assert_error(response, 422, "invalid_request")
    assert "field we do not accept" in message_of(response)
    assert "cnic" not in response.text.lower()
    assert "PRIVATE-CNIC-42101" not in response.text


def test_extra_field_in_a_row_names_the_row(client):
    bill = invented_bill()
    bill["tax_rows"][2]["something"] = 1

    response = send(client, bill=bill)

    assert message_of(response) == "The request has a field we do not accept (in Taxes, row 3)."


def test_broken_json_returns_422(client):
    response = send_raw(client, '{"document_type": "ke_bill", "bill": {')

    assert_error(response, 422, "invalid_request")
    assert message_of(response) == "The request is not valid JSON."


def test_upload_routes_keep_their_file_sentence(client):
    upload = client.post(UPLOAD_PATH, data={"something_else": "value"})
    check = send_raw(client, "[]")

    assert "form field named 'file'" in message_of(upload)
    assert "file" not in message_of(check)


# --- AC10: size gate through the whole app ---


def test_check_request_over_64_kb_returns_413(client):
    response = send_raw(client, " " * 65_537)

    assert_error(response, 413, "request_too_large")
    assert "file" not in message_of(response).lower()


def test_check_request_without_content_length_returns_411(client):
    def body_in_pieces():
        yield b'{"document_type": "not_a_bill"}'

    response = client.post(CHECK_PATH, content=body_in_pieces(),
                           headers={"content-type": "application/json"})

    assert_error(response, 411, "length_required")


# --- AC17: logs hold no bill content ---


def test_logs_hold_no_bill_values_or_labels(client, caplog):
    caplog.set_level(logging.DEBUG)  # everything, from every library
    bill = invented_bill(bill_charge_mode="PRIVATE-MODE-Z")
    # A protected label and an odd rate, so R1 and R2 run and warn with them.
    bill["charge_rows"][1].update(label="PRIVATE-LABEL-Q7 (Protected)", amount=98765.43,
                                  rate=19.8765)
    bill["charge_rows"][0].update(rate=432.1987)
    month_bill = invented_bill(bill_month="Mar-24")
    bad = invented_bill()
    bad["secret_field_name"] = "PRIVATE-VALUE-88"

    ok_reply = send(client, bill=bill)
    month_reply = send(client, bill=month_bill)
    bad_reply = send(client, bill=bad)

    assert ok_reply.status_code == 200
    assert month_reply.status_code == 200
    rate_checks = {c["id"]: c["status"] for c in ok_reply.json()["checks"]}
    assert (rate_checks["R1"], rate_checks["R2"]) == ("warn", "warn")  # they really ran
    assert bad_reply.status_code == 422
    for private in ["PRIVATE-LABEL-Q7", "98765.43", "PRIVATE-MODE-Z", "Mar-24",
                    "secret_field_name", "PRIVATE-VALUE-88", "Variable Upto", "6040.0",
                    "19.8765", "432.1987", "Protected", "TEST-ROUND-NUMBERS"]:
        assert private not in caplog.text, private
    # And the lines we do want are there.
    assert f"path={CHECK_PATH} status=200" in caplog.text
    assert f"path={CHECK_PATH} status=422" in caplog.text
