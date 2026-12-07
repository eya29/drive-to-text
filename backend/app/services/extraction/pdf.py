"""Read the text layer of native PDFs with pypdfium2 (PDFium, BSD-3-Clause / Apache-2.0)."""

import threading
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from app.services.extraction.errors import CorruptPdfError, EncryptedPdfError

# PDFium is not thread-safe. Files are processed in worker threads, so every call into
# PDFium, in this module and any other, must hold this lock.
PDFIUM_LOCK = threading.Lock()

# Opening fails with one of these when the file is protected rather than damaged: a missing
# password, or a security handler PDFium doesn't support (certificate encryption, for example).
PROTECTED_PDF_ERROR_CODES = frozenset({pdfium_c.FPDF_ERR_PASSWORD, pdfium_c.FPDF_ERR_SECURITY})

# PDFium replaces a hyphen at the end of a line, and the line break after it, with a marker:
# U+FFFE from get_text_range, U+0002 from older text APIs. The hyphen and line break are put
# back, so the text reads as it is printed.
LINE_END_HYPHEN_MARKERS = ("￾", "\x02")
LINE_END_HYPHEN = "-\n"
# Control characters carry no text. Tab and line feed are kept; carriage returns are turned
# into line feeds before this table is applied.
CONTROL_CHARACTERS = dict.fromkeys([*range(0x00, 0x09), *range(0x0B, 0x20), 0x7F])


@dataclass(frozen=True)
class PdfPageText:
    index: int  # 0-based page number
    text: str  # Empty when the page has no text layer (a scanned page, a blank page).


def extract_text_layer(content: bytes) -> list[PdfPageText]:
    """Return the text layer of every page, in page order.

    Raises EncryptedPdfError or CorruptPdfError when the PDF can't be read.
    PDFs protected only by an owner password (print or copy restrictions) open normally.
    """
    with PDFIUM_LOCK:
        document = open_pdf(content)
        try:
            return [_read_page(document, index) for index in range(len(document))]
        finally:
            document.close()


def open_pdf(content: bytes) -> pdfium.PdfDocument:
    """Open a PDF, turning PDFium failures into user-facing errors. Caller holds PDFIUM_LOCK."""
    # PDFium also refuses PDFs with zero pages, so they are reported as damaged too.
    try:
        return pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        if error.err_code in PROTECTED_PDF_ERROR_CODES:
            raise EncryptedPdfError() from error
        raise CorruptPdfError() from error


def _read_page(document: pdfium.PdfDocument, index: int) -> PdfPageText:
    # A document can open while one of its pages is broken (missing page object,
    # unreadable content): that is a damaged PDF too, not an internal error.
    try:
        page = document[index]
        try:
            text_page = page.get_textpage()
            try:
                # get_text_range returns every character of the text layer. get_text_bounded
                # would drop text placed outside the page box, and a page left with no text
                # would then be mistaken for a scan.
                raw_text = text_page.get_text_range()
            finally:
                text_page.close()
        finally:
            page.close()
    except pdfium.PdfiumError as error:
        raise CorruptPdfError() from error
    return PdfPageText(index=index, text=normalise_text(raw_text))


def normalise_text(text: str) -> str:
    """Clean PDFium's raw text for display.

    Unifies line endings, restores hyphens at line ends, removes control characters and
    trailing spaces.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for marker in LINE_END_HYPHEN_MARKERS:
        text = text.replace(marker, LINE_END_HYPHEN)
    text = text.translate(CONTROL_CHARACTERS)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()
