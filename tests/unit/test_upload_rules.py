"""Unit tests: each calls one upload rule directly, with no server and no HTTP.
(Integration tests, in tests/integration, send real requests through the whole app.)
"""
import io

import pytest
from pypdf import PdfWriter

from app.core.errors import AppError
from app.core.limits import megabytes, too_large_message
from app.services.upload import check_pdf_pages, check_size, detect_file_type

MAX_BYTES = 4 * 1024 * 1024  # 4 MB, the app's default limit


def make_pdf(pages, user_password=None, owner_password=None) -> bytes:
    """A small PDF of blank pages, built in memory (no files on disk).

    RC4 encryption needs no extra package; it is enough to test the rules.
    """
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    if user_password is not None or owner_password is not None:
        writer.encrypt(user_password=user_password or "", owner_password=owner_password,
                       algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize(
    "data, expected",
    [
        pytest.param(b"%PDF-1.7\n...", "pdf", id="pdf"),
        pytest.param(b"\x89PNG\r\n\x1a\n...", "png", id="png"),
        pytest.param(b"\xff\xd8\xff\xe0...", "jpeg", id="jpeg"),
        pytest.param(b"hello, I am text", None, id="txt"),
        # The same kind of bytes a notes.txt renamed to bill.jpg would have:
        # the name says JPEG, the content does not.
        pytest.param(b"meter notes saved as bill.jpg", None, id="txt-renamed-jpg"),
        pytest.param(b"", None, id="empty"),
    ],
)
def test_detect_file_type(data, expected):
    assert detect_file_type(data) == expected


def test_empty_file_is_refused():
    with pytest.raises(AppError) as caught:
        check_size(0, MAX_BYTES)

    assert caught.value.code == "empty_file"
    assert caught.value.status_code == 400


def test_file_of_exactly_the_limit_is_allowed():
    # check_size returns nothing; passing means it did not raise.
    check_size(MAX_BYTES, MAX_BYTES)


def test_file_one_byte_over_the_limit_is_refused():
    with pytest.raises(AppError) as caught:
        check_size(MAX_BYTES + 1, MAX_BYTES)

    assert caught.value.code == "file_too_large"
    assert caught.value.status_code == 413
    assert caught.value.message == "The file is too large. The limit is 4 MB."


@pytest.mark.parametrize(
    "size_bytes, expected",
    [(4 * 1024 * 1024, "4"), (1_572_864, "1.5"), (8 * 1024 * 1024, "8")],
    ids=["4mb", "1.5mb", "8mb"],
)
def test_megabytes_reads_naturally(size_bytes, expected):
    assert megabytes(size_bytes) == expected


def test_too_large_message_follows_the_limit():
    # If the limit changes, the message changes with it: no stale "5 MB".
    assert too_large_message(8 * 1024 * 1024) == "The file is too large. The limit is 8 MB."


# --- PDF page count (F2 AC3) ---


def test_pdf_with_3_pages_is_accepted():
    assert check_pdf_pages(make_pdf(3), max_pages=3) == 3


def test_pdf_with_4_pages_is_refused():
    with pytest.raises(AppError) as caught:
        check_pdf_pages(make_pdf(4), max_pages=3)

    assert (caught.value.code, caught.value.status_code) == ("too_many_pages", 422)
    assert "4 pages" in caught.value.message


def test_pdf_with_only_an_owner_password_is_accepted():
    # Encrypted, but it opens without a password, so its pages can be counted.
    data = make_pdf(2, user_password="", owner_password="owner-secret")

    assert check_pdf_pages(data, max_pages=3) == 2


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(make_pdf(2, user_password="open-me", owner_password="owner-secret"),
                     id="needs-password"),
        pytest.param(b"%PDF-1.7 pretend document", id="broken"),
        pytest.param(make_pdf(2)[:200], id="cut-short"),
    ],
)
def test_pdf_whose_pages_cannot_be_counted_is_refused(data):
    with pytest.raises(AppError) as caught:
        check_pdf_pages(data, max_pages=3)

    assert (caught.value.code, caught.value.status_code) == ("unreadable_pdf", 422)
