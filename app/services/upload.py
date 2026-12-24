"""Rules that decide whether an uploaded file is accepted.

Plain functions that take bytes, with no FastAPI imports, so they can be unit
tested without a server. They never save or log what they are given.
"""
from app.core.errors import AppError
from app.core.limits import too_large_message


def detect_file_type(data: bytes) -> str | None:
    """Tell the file type from its first bytes (the "magic bytes").

    The file name and the browser's Content-Type are ignored, because anyone
    can change them.

    Returns "pdf", "png", "jpeg", or None for anything else.

    Signatures:
        PDF   starts with b"%PDF-"
        PNG   starts with b"\\x89PNG\\r\\n\\x1a\\n"
        JPEG  starts with b"\\xff\\xd8\\xff"

    Examples:
        detect_file_type(b"%PDF-1.7 ...")        -> "pdf"
        detect_file_type(b"\\xff\\xd8\\xff\\xe0...") -> "jpeg"
        detect_file_type(b"hello, I am text")    -> None
    """
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    # Anything else, including an empty file, is not a type we accept.
    return None


def check_size(size_bytes: int, max_bytes: int) -> None:
    """Raise AppError if the file is empty or bigger than the limit."""
    if size_bytes == 0:
        raise AppError("empty_file", "The file is empty. Please choose your bill again.", 400)
    if size_bytes > max_bytes:
        raise AppError("file_too_large", too_large_message(max_bytes), 413)


def require_supported_type(data: bytes) -> str:
    """Return the file type, or raise AppError if we cannot read this kind of file."""
    file_type = detect_file_type(data)
    if file_type is None:
        raise AppError(
            "unsupported_type",
            "This file type is not supported. Send a JPEG or PNG photo of the bill, "
            "or the PDF bill.",
            415,
        )
    return file_type
