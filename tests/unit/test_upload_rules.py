"""Unit tests: each calls one upload rule directly, with no server and no HTTP.
(Integration tests, in tests/integration, send real requests through the whole app.)

The detect_file_type tests fail until the TODO in app/services/upload.py is written.
"""
import pytest

from app.core.errors import AppError
from app.services.upload import check_size, detect_file_type

MAX_BYTES = 5_242_880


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
