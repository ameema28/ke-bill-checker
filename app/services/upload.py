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


def check_pdf_pages(data: bytes, max_pages: int) -> int:
    """Count a PDF's pages before any AI call; raise AppError if we cannot or it has too many.

    pypdf is used only to count pages. Encryption alone is fine: a PDF with
    only an owner password (it opens without one) is counted and accepted.
    A PDF that needs a password to open, or a broken file, cannot be counted
    and is refused. Any exception counts, because pypdf's docs warn that broken
    files may raise other errors than its own.

    Examples:
        a normal 2-page bill     -> 2
        a 4-page PDF (max 3)     -> AppError too_many_pages (422)
        needs a password to open -> AppError unreadable_pdf (422)
    """
    from io import BytesIO

    from pypdf import PdfReader  # loaded only when a PDF arrives

    try:
        pages = len(PdfReader(BytesIO(data), strict=False).pages)
    except Exception:
        pages = 0
    if pages == 0:
        raise AppError(
            "unreadable_pdf",
            "We couldn't open this PDF. It may be damaged or need a password. "
            "Please upload the PDF bill as you received it, or a photo of the bill.",
            422,
        )
    if pages > max_pages:
        raise AppError(
            "too_many_pages",
            f"This PDF has {pages} pages. Please upload one bill of at most {max_pages} pages.",
            422,
        )
    return pages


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
