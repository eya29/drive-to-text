"""Telling a file's real type from its first bytes, whatever its name says."""

import pytest

from app.services.extraction.sniff import FileKind, detect_file_kind

PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
JPEG_HEADER = b"\xff\xd8\xff\xe0\x00\x10JFIF"


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj", FileKind.PDF),
        (b"%PDF-2.0\n", FileKind.PDF),
        (b"\xef\xbb\xbf\r\n%PDF-1.4\n", FileKind.PDF),  # junk before the header
        (b"\x00" * 1023 + b"%PDF-1.4\n", FileKind.PDF),  # header starts on the last allowed byte
        (PNG_HEADER, FileKind.PNG),
        (JPEG_HEADER, FileKind.JPEG),
        (b"\xff\xd8\xff\xe1\x00\x18Exif", FileKind.JPEG),  # EXIF variant
    ],
)
def test_detects_supported_kinds(content: bytes, expected: FileKind) -> None:
    assert detect_file_kind(content) == expected


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"%PD",  # truncated header
        b"GIF89a\x01\x00",
        b"PK\x03\x04",  # zip, docx, pptx
        b"<!DOCTYPE html><html>Sign in to Google</html>",  # an HTML error page
        b"\x00" * 1024 + b"%PDF-1.7",  # header too far into the file
        b"\x89PNG",  # truncated PNG signature
    ],
)
def test_rejects_everything_else(content: bytes) -> None:
    assert detect_file_kind(content) is None
