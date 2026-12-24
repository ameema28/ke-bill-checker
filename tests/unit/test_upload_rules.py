"""Unit tests: each calls one upload rule directly, with no server and no HTTP.
(Integration tests, in tests/integration, send real requests through the whole app.)
"""
import pytest

from app.core.errors import AppError
from app.core.limits import megabytes, too_large_message
from app.services.upload import check_size, detect_file_type

MAX_BYTES = 4 * 1024 * 1024  # 4 MB, the app's default limit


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
