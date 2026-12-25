"""Integration tests for POST /api/v1/bills/extract (F2), through the whole app.

The AI services and the request log are swapped for fakes with FastAPI's
dependency_overrides: no network, no database, no real AI call. The fakes
count their calls, so each refusal can prove it cost nothing.

AC numbers refer to docs/REQUIREMENTS.md, section F2.
"""
import json
import logging
import threading

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.api.bills import get_log_store, get_providers
from app.core.config import Settings
from app.core.limits import EXTRACT_PATH
from app.main import create_app
from app.schemas import BillRecord
from app.services import upload
from tests.fakes import Fail, FakeClock, FakeLogStore, FakeProvider, Ok, golden_case
from tests.integration.test_api_f1 import (
    JPEG_BYTES,
    MAX_BYTES,
    PNG_BYTES,
    assert_error,
    watch_for_disk_use,
)

# No keys and no database: nothing real can be reached even if an override is forgotten.
SETTINGS = Settings(GEMINI_API_KEY=None, ANTHROPIC_API_KEY=None, DATABASE_URL=None)


def make_pdf(pages: int) -> bytes:
    """A real PDF of blank pages, built in memory."""
    from io import BytesIO

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class Setup:
    """An app whose AI services and log store are fakes we can inspect."""

    def __init__(self, gemini_script=(), claude_script=(), store=None,
                 settings=SETTINGS, fake_providers=True, fake_store=True):
        clock = FakeClock()
        self.gemini = FakeProvider("gemini", gemini_script, clock)
        self.claude = FakeProvider("claude", claude_script, clock)
        self.store = store if store is not None else FakeLogStore()
        app = create_app(settings)
        if fake_providers:
            app.dependency_overrides[get_providers] = lambda: [self.gemini, self.claude]
        if fake_store:
            app.dependency_overrides[get_log_store] = lambda: self.store
        self.client = TestClient(app)

    def send(self, data, name="bill.png"):
        return self.client.post(EXTRACT_PATH, files={"file": (name, data)})

    @property
    def ai_calls(self):
        return self.gemini.calls + self.claude.calls

    def assert_nothing_spent(self):
        assert self.ai_calls == 0
        assert self.store.reserve_calls == 0


def reply_for(document_type, bill=None):
    return json.dumps({"document_type": document_type, "bill": bill})


# --- AC1: the reply ---


def test_ke_bill_returns_document_type_bill_and_read_by():
    setup = Setup([Ok()])

    response = setup.send(PNG_BYTES)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"document_type", "bill", "read_by"}
    assert body["document_type"] == "ke_bill"
    assert body["read_by"] == "gemini"
    expected = BillRecord.model_validate(golden_case("dev-01")["bill"])
    assert BillRecord.model_validate(body["bill"]) == expected
    assert body["bill"]["previous_reading_date"] is None
    assert [(row.provider, row.outcome) for row in setup.store.rows] == [("gemini", "ok")]


def test_fallback_reply_names_claude():
    setup = Setup([Fail("auth_error")], [Ok()])

    response = setup.send(JPEG_BYTES, name="bill.jpg")

    assert response.status_code == 200
    assert response.json()["read_by"] == "claude"


def test_small_pdf_is_read():
    setup = Setup([Ok()])

    response = setup.send(make_pdf(2), name="bill.pdf")

    assert response.status_code == 200
    assert setup.gemini.calls == 1


# --- AC4: another company's bill, or not a bill ---


@pytest.mark.parametrize("document_type", ["other_bill", "not_a_bill"])
def test_not_a_ke_bill_gives_200_with_null_bill(document_type):
    # Even if the AI sends figures, they are dropped for a bill we cannot check.
    some_bill = golden_case("dev-01")["bill"]
    setup = Setup([Ok(reply_for(document_type, some_bill))])

    response = setup.send(PNG_BYTES)

    assert response.status_code == 200
    assert response.json() == {"document_type": document_type, "bill": None, "read_by": "gemini"}


# --- AC2: all F1 upload rules hold on this path, and cost nothing ---


def test_oversized_upload_returns_413_before_any_ai_call():
    setup = Setup([Ok()])

    response = setup.send(b"x" * (MAX_BYTES + 100_000))

    assert_error(response, 413, "file_too_large")
    setup.assert_nothing_spent()


def test_file_one_byte_over_the_limit_returns_413():
    # Passes the Content-Length gate; the second guard in the route refuses it.
    setup = Setup([Ok()])

    response = setup.send(PNG_BYTES + b"x" * (MAX_BYTES + 1 - len(PNG_BYTES)))

    assert_error(response, 413, "file_too_large")
    setup.assert_nothing_spent()


def test_missing_content_length_returns_411():
    setup = Setup([Ok()])

    def body_in_pieces():
        yield b"some bytes"

    response = setup.client.post(EXTRACT_PATH, content=body_in_pieces())

    assert_error(response, 411, "length_required")
    setup.assert_nothing_spent()


def test_wrong_type_returns_415():
    setup = Setup([Ok()])

    response = setup.send(b"these are just words", name="bill.jpg")

    assert_error(response, 415, "unsupported_type")
    setup.assert_nothing_spent()


def test_empty_file_returns_400():
    setup = Setup([Ok()])

    assert_error(setup.send(b""), 400, "empty_file")
    setup.assert_nothing_spent()


def test_missing_file_field_returns_422():
    setup = Setup([Ok()])

    response = setup.client.post(EXTRACT_PATH, data={"something_else": "value"})

    assert_error(response, 422, "invalid_request")
    setup.assert_nothing_spent()


def test_3_mb_upload_stays_in_memory(monkeypatch):
    rolled_to_disk = watch_for_disk_use(monkeypatch)
    setup = Setup([Ok()])

    response = setup.send(PNG_BYTES + b"x" * (3 * 1024 * 1024))

    assert response.status_code == 200
    assert rolled_to_disk == [False]


# --- AC3: PDF pages, counted before any AI call ---


def test_four_page_pdf_returns_422_and_makes_no_ai_call():
    setup = Setup([Ok()])

    response = setup.send(make_pdf(4), name="bill.pdf")

    assert_error(response, 422, "too_many_pages")
    assert "4 pages" in response.json()["error"]["message"]
    setup.assert_nothing_spent()


def test_pdf_that_cannot_be_opened_returns_422_and_makes_no_ai_call():
    setup = Setup([Ok()])

    response = setup.send(b"%PDF-1.7 not really a pdf", name="bill.pdf")

    assert_error(response, 422, "unreadable_pdf")
    setup.assert_nothing_spent()


def test_pdf_pages_are_counted_in_a_worker_thread(monkeypatch):
    # The count must not block the event loop, which serves every other request.
    threads = {}
    real_count = upload.check_pdf_pages

    def count_and_note_thread(data, max_pages):
        threads["count"] = threading.get_ident()
        return real_count(data, max_pages)

    class ThreadNotingProvider(FakeProvider):
        async def call(self, data, file_type, timeout_s):
            threads["event_loop"] = threading.get_ident()
            return await super().call(data, file_type, timeout_s)

    monkeypatch.setattr(upload, "check_pdf_pages", count_and_note_thread)
    setup = Setup()
    setup.gemini = ThreadNotingProvider("gemini", [Ok()], FakeClock())

    response = setup.send(make_pdf(1), name="bill.pdf")

    assert response.status_code == 200
    assert threads["count"] != threads["event_loop"]


# --- AC10, AC11: spending limits ---


def test_daily_cap_returns_429_with_retry_after_and_no_ai_call():
    setup = Setup([Ok()], store=FakeLogStore(cap_usd=0.0))

    response = setup.send(PNG_BYTES)

    assert_error(response, 429, "daily_cap_reached")
    # The fake store's "now" is 24 Dec 12:00 UTC = 17:00 in Karachi: 7 hours to midnight.
    assert response.headers["Retry-After"] == str(7 * 3600)
    assert setup.ai_calls == 0


def test_per_minute_limit_returns_429_with_retry_after_and_no_ai_call():
    setup = Setup([Ok()], store=FakeLogStore(max_calls=0))

    response = setup.send(PNG_BYTES)

    assert_error(response, 429, "too_many_requests")
    assert response.headers["Retry-After"] == "60"
    assert setup.ai_calls == 0


# --- AC12: the database ---


def test_database_down_returns_503_and_no_ai_call():
    setup = Setup([Ok()], store=FakeLogStore(fail_reserve_at=1))

    response = setup.send(PNG_BYTES)

    assert_error(response, 503, "database_unavailable")
    assert setup.ai_calls == 0


def test_real_log_store_without_database_url_returns_503_and_no_ai_call(monkeypatch):
    # The real get_log_store, not a fake: with no DATABASE_URL it must fail
    # safe. The variable is removed so this test can never reach a real database.
    from app.core.database import get_engine

    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_engine.cache_clear()
    setup = Setup([Ok()], fake_store=False)

    try:
        response = setup.send(PNG_BYTES)
    finally:
        get_engine.cache_clear()

    assert_error(response, 503, "database_unavailable")
    assert setup.ai_calls == 0


def test_log_update_failing_after_a_good_read_still_returns_the_bill():
    setup = Setup([Ok()], store=FakeLogStore(fail_finish=True))

    response = setup.send(PNG_BYTES)

    assert response.status_code == 200
    assert response.json()["document_type"] == "ke_bill"


# --- AC6: no provider succeeds ---


def test_all_providers_failing_returns_503():
    # invalid_output is retried without a pause, so the test does not sleep.
    bad = [Fail("invalid_output"), Fail("invalid_output")]
    setup = Setup(bad, list(bad))

    response = setup.send(PNG_BYTES)

    assert_error(response, 503, "extraction_unavailable")
    assert (setup.gemini.calls, setup.claude.calls) == (2, 2)


def test_no_api_key_returns_503():
    # The real get_providers with no keys set: an empty chain.
    setup = Setup(fake_providers=False)

    response = setup.send(PNG_BYTES)

    assert_error(response, 503, "extraction_unavailable")
    assert setup.store.reserve_calls == 0


# --- privacy: logs and replies ---


def test_logs_hold_no_bill_values_file_name_or_key(caplog):
    fake_key = "TEST-KEY-NOT-REAL-7d1e"
    settings = Settings(GEMINI_API_KEY=fake_key, ANTHROPIC_API_KEY=fake_key, DATABASE_URL=None)
    setup = Setup([Ok()], settings=settings)
    caplog.set_level(logging.DEBUG)  # everything, from every library

    response = setup.send(PNG_BYTES, name="my-private-bill-name.png")

    assert response.status_code == 200
    bill = golden_case("dev-01")["bill"]
    values = [bill["bill_month"], bill["tariff_code"], bill["issue_date"], bill["due_date"],
              str(bill["amount_payable_within_due_date"]), str(bill["electricity_charges"])]
    values += [row["label"] for row in bill["charge_rows"] + bill["tax_rows"]]
    for value in values:
        assert value not in caplog.text, value
    assert "my-private-bill-name" not in caplog.text
    assert fake_key not in caplog.text
    assert fake_key not in response.text
    # And the lines we do want are there.
    assert f"path={EXTRACT_PATH} status=200" in caplog.text
    assert "extraction_call provider=gemini" in caplog.text
