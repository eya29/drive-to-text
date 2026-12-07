"""Detect a file's real type from its first bytes.

The routing decision never relies on the file name or the MIME type reported by Drive:
a PNG renamed to .pdf, or a corrupt upload, must not reach the wrong extractor.
"""

from enum import StrEnum

PDF_SIGNATURE = b"%PDF-"
# PDF readers accept the header anywhere in the first kilobyte, and some generators put
# a few junk bytes before it.
PDF_HEADER_SEARCH_BYTES = 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"


class FileKind(StrEnum):
    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"


def detect_file_kind(content: bytes) -> FileKind | None:
    """Return the file kind, or None when the content is none of the supported formats."""
    if content.startswith(PNG_SIGNATURE):
        return FileKind.PNG
    if content.startswith(JPEG_SIGNATURE):
        return FileKind.JPEG
    # The header must start within the first kilobyte; it may end a few bytes after it.
    if content.find(PDF_SIGNATURE, 0, PDF_HEADER_SEARCH_BYTES + len(PDF_SIGNATURE) - 1) != -1:
        return FileKind.PDF
    return None
