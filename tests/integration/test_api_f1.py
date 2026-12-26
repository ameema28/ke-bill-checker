"""Integration tests: each sends a request through the whole app with TestClient.
(Unit tests, in tests/unit, call one function directly with no server.)

AC numbers refer to docs/REQUIREMENTS.md, section F1.
"""
import asyncio
import logging
import re

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from app.core.config import Settings
from app.core.limits import (
    CHECK_PATH,
    EXTRACT_PATH,
    MULTIPART_OVERHEAD_BYTES,
    UPLOAD_PATH,
    RequestSizeLimitMiddleware,
)
from app.main import create_app
from app.services import upload

MAX_BYTES = 4 * 1024 * 1024  # 4 MB, the app's default limit

# Vercel refuses request bodies over 4.5 MB with its own reply. Taken as
# decimal megabytes, the stricter of the two ways to read "4.5 MB".
VERCEL_BODY_LIMIT_BYTES = 4_500_000

# Tiny stand-ins: only the first bytes matter, so no real images are needed.
JPEG_BYTES = b"\xff\xd8\xff\xe0 pretend photo"
PNG_BYTES = b"\x89PNG\r\n\x1a\n pretend image"
PDF_BYTES = b"%PDF-1.7 pretend document"


@pytest.fixture
def client():
    return TestClient(create_app())


def upload_file(client, data, name="bill.jpg"):
    return client.post(UPLOAD_PATH, files={"file": (name, data)})


def assert_error(response, status_code, code):
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code


def fake_detect_file_type(data):
    """Stands in for the real detect_file_type in the logging and memory tests.

    Those tests need an accepted upload but are not about type detection, so a
    bug in detection cannot make them fail. It is put in place with monkeypatch
    inside those tests only, and pytest removes it again afterwards.
    """
    return "jpeg"


# --- AC1, AC2: health and home page ---


def test_health_returns_ok_and_version(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.7.0"}


def test_health_works_without_database_url():
    # /health must never depend on the database: a sleeping Neon database
    # or a missing setting must not make the app look broken.
    client = TestClient(create_app(Settings(DATABASE_URL=None)))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_home_page_has_form_and_legal_text(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    # Since F6 (0.7.0) the file inputs have no name and stand in no form, so a
    # browser without JavaScript cannot post the uncovered photo.
    file_inputs = re.findall(r'<input type="file"[^>]*>', page)
    assert len(file_inputs) == 2  # the camera and the file picker
    assert all(" name=" not in file_input for file_input in file_inputs)
    assert "multipart/form-data" not in page and 'method="post"' not in page.lower()
    # AC14: one banner carries both warnings.
    assert page.count("not affiliated with K-Electric") == 1
    assert "not financial or legal advice" in page
    # The privacy note itself is the F2 text since slice C (tests/integration/test_page_f2.py).
    assert "What happens to your bill" in page
    assert "Your bill stays private." not in page  # old heading, replaced 25 Dec 2026
    # The F4 report note is in the page but hidden; it is shown only with a report.
    note = page.split('id="report-note" hidden>', 1)[1].split("</div>", 1)[0]
    assert "This report checks" in note
    assert page.count("This report checks") == 1
    assert "{rules_as_of}" not in page  # no unfilled placeholder
    # The page states the limit the server really enforces.
    assert "up to 4 MB" in page
    assert "5 MB" not in page


# --- AC3: accepted files ---


@pytest.mark.parametrize(
    "data, file_type",
    [(JPEG_BYTES, "jpeg"), (PNG_BYTES, "png"), (PDF_BYTES, "pdf")],
    ids=["jpeg", "png", "pdf"],
)
def test_supported_file_is_accepted(client, data, file_type):
    response = upload_file(client, data)

    assert response.status_code == 200
    assert response.json() == {
        "accepted": True,
        "file_type": file_type,
        "size_bytes": len(data),
    }


# --- AC4, AC5: size rules ---


def test_empty_file_returns_400(client):
    assert_error(upload_file(client, b""), 400, "empty_file")


def test_file_one_byte_over_the_limit_returns_413(client):
    # Small enough overall to pass the Content-Length gate, so this proves the
    # second guard inside the endpoint.
    response = upload_file(client, b"x" * (MAX_BYTES + 1))

    assert_error(response, 413, "file_too_large")
    assert "4 MB" in response.json()["error"]["message"]


def test_upload_gate_stays_below_vercel_body_limit():
    # If our gate allowed more than Vercel accepts, a big upload would get
    # Vercel's own reply (not our JSON shape) instead of our clear message.
    largest_request_we_accept = Settings().MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES

    assert largest_request_we_accept < VERCEL_BODY_LIMIT_BYTES


def run_gate_alone(path, headers):
    """Send one request straight to the size gate and return what it replied.

    The app behind the gate and the body both fail the test if touched, so a
    reply here proves the gate answered from the headers alone.
    """
    async def app_must_not_run(scope, receive, send):
        raise AssertionError("the request reached the app")

    async def body_must_not_be_read():
        raise AssertionError("the body was read")

    sent_messages = []

    async def record_reply(message):
        sent_messages.append(message)

    middleware = RequestSizeLimitMiddleware(app_must_not_run, MAX_BYTES)
    scope = {"type": "http", "method": "POST", "path": path, "headers": headers}
    asyncio.run(middleware(scope, body_must_not_be_read, record_reply))
    return sent_messages


# The paths are written out (not read from size_rules), so removing one from
# the gate makes these tests fail.
@pytest.mark.parametrize("path", [UPLOAD_PATH, EXTRACT_PATH], ids=["upload", "extract"])
def test_oversized_content_length_returns_413_without_reading_body(path):
    too_big = str(MAX_BYTES + 65_536 + 1).encode()

    sent_messages = run_gate_alone(path, [(b"content-length", too_big)])

    assert sent_messages[0]["status"] == 413
    assert b'"file_too_large"' in sent_messages[1]["body"]
    assert b"The limit is 4 MB." in sent_messages[1]["body"]


@pytest.mark.parametrize(
    "path", [UPLOAD_PATH, EXTRACT_PATH, CHECK_PATH], ids=["upload", "extract", "check"]
)
def test_missing_content_length_is_refused_by_the_gate_alone(path):
    sent_messages = run_gate_alone(path, [])

    assert sent_messages[0]["status"] == 411
    assert b'"length_required"' in sent_messages[1]["body"]


def test_check_request_over_64_kb_returns_413_without_reading_body():
    sent_messages = run_gate_alone(CHECK_PATH, [(b"content-length", b"65537")])

    assert sent_messages[0]["status"] == 413
    body = sent_messages[1]["body"]
    assert b'"request_too_large"' in body
    assert b"The limit is 64 KB." in body
    assert b"file" not in body.lower()  # no file is sent to /check


def test_check_request_of_exactly_64_kb_passes_the_gate():
    reached = []

    async def app(scope, receive, send):
        reached.append(scope["path"])

    middleware = RequestSizeLimitMiddleware(app, MAX_BYTES)
    scope = {"type": "http", "method": "POST", "path": CHECK_PATH,
             "headers": [(b"content-length", b"65536")]}
    asyncio.run(middleware(scope, None, None))

    assert reached == [CHECK_PATH]


def test_check_411_does_not_talk_about_an_upload():
    body = run_gate_alone(CHECK_PATH, [])[1]["body"]

    assert b"upload" not in body.lower()


def test_gate_lets_other_paths_through_untouched():
    # /health has no body and no Content-Length; the gate must not ask for one.
    reached = []

    async def app(scope, receive, send):
        reached.append(scope["path"])

    middleware = RequestSizeLimitMiddleware(app, MAX_BYTES)
    scope = {"type": "http", "method": "GET", "path": "/health", "headers": []}
    asyncio.run(middleware(scope, None, None))

    assert reached == ["/health"]


def test_oversized_upload_through_the_whole_app_returns_413(client):
    # Proves that create_app really installs the gate.
    response = upload_file(client, b"x" * (MAX_BYTES + 100_000))

    assert_error(response, 413, "file_too_large")


def test_missing_content_length_returns_411(client):
    # A generator has no known length, so the client sends no Content-Length.
    def body_in_pieces():
        yield b"some bytes"

    response = client.post(UPLOAD_PATH, content=body_in_pieces())

    assert_error(response, 411, "length_required")


# --- AC6: wrong type ---


@pytest.mark.parametrize(
    "name",
    ["notes.txt", "bill.jpg"],
    ids=["txt", "txt-renamed-jpg"],
)
def test_text_file_returns_415_whatever_its_name(client, name):
    response = upload_file(client, b"these are just words", name=name)

    assert_error(response, 415, "unsupported_type")
    assert "PDF" in response.json()["error"]["message"]


# --- AC7, AC8: error shape ---


def test_missing_file_field_returns_422_in_our_shape(client):
    response = client.post(UPLOAD_PATH, data={"something_else": "value"})

    assert_error(response, 422, "invalid_request")


def test_unknown_address_returns_404_in_our_shape(client):
    assert_error(client.get("/no-such-page"), 404, "http_error")


def test_unexpected_error_returns_generic_500(monkeypatch):
    def broken_check_size(size_bytes, max_bytes):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(upload, "check_size", broken_check_size)
    # By default TestClient re-raises server errors inside the test; we want to
    # see the reply a real user would get.
    client = TestClient(create_app(), raise_server_exceptions=False)

    response = upload_file(client, JPEG_BYTES)

    assert_error(response, 500, "internal_error")
    assert "secret internal detail" not in response.text
    assert "Traceback" not in response.text


# --- AC9: privacy ---


def test_log_has_no_file_bytes_or_file_name(client, caplog, monkeypatch):
    monkeypatch.setattr(upload, "detect_file_type", fake_detect_file_type)
    # Capture everything, from every library, down to DEBUG.
    caplog.set_level(logging.DEBUG)
    data = b"\xff\xd8\xff PRIVATE-BILL-CONTENT"

    response = upload_file(client, data, name="my-private-name.jpg")

    assert response.status_code == 200
    assert "PRIVATE-BILL-CONTENT" not in caplog.text
    assert "my-private-name" not in caplog.text
    # And the line we do want is there.
    assert "request_id=" in caplog.text
    assert f"path={UPLOAD_PATH}" in caplog.text
    assert "status=200" in caplog.text
    assert "latency_ms=" in caplog.text
    assert f"size_bytes={len(data)}" in caplog.text
    assert "file_type=jpeg" in caplog.text


def watch_for_disk_use(monkeypatch):
    """Return a list that records, at each read, whether the upload was on disk."""
    rolled_to_disk = []
    real_read = UploadFile.read

    async def read_and_note_where_the_file_is(self, size=-1):
        # `_rolled` is True once Python has moved the temporary file to disk.
        rolled_to_disk.append(self.file._rolled)
        return await real_read(self, size)

    monkeypatch.setattr(UploadFile, "read", read_and_note_where_the_file_is)
    return rolled_to_disk


def test_3_mb_upload_stays_in_memory(client, monkeypatch):
    monkeypatch.setattr(upload, "detect_file_type", fake_detect_file_type)
    rolled_to_disk = watch_for_disk_use(monkeypatch)

    response = upload_file(client, b"x" * (3 * 1024 * 1024))

    assert response.status_code == 200
    assert rolled_to_disk == [False]


def test_in_memory_limit_follows_the_upload_limit(monkeypatch):
    # create_app changes a process-wide Starlette value. Registering it with
    # monkeypatch first means pytest puts the old value back after this test.
    monkeypatch.setattr(
        MultiPartParser, "spool_max_size", MultiPartParser.spool_max_size
    )
    rolled_to_disk = watch_for_disk_use(monkeypatch)
    settings = Settings(MAX_UPLOAD_BYTES=8 * 1024 * 1024)
    client = TestClient(create_app(settings))
    seven_mb_photo = JPEG_BYTES + b"x" * (7 * 1024 * 1024)

    response = upload_file(client, seven_mb_photo)

    assert response.status_code == 200
    assert rolled_to_disk == [False]
