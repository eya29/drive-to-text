"""Read the text layer of native PDFs with pypdfium2 (PDFium, BSD-3-Clause / Apache-2.0)."""

import threading
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from app.services.extraction.errors import CorruptPdfError, EncryptedPdfError

# PDFium is not thread-safe. Files are processed in worker threads, so every call into
# PDFium, in this module and any other, must hold this lock.
PDFIUM_LOCK = threading.Lock()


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
        if error.err_code == pdfium_c.FPDF_ERR_PASSWORD:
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
    """Unify line endings and drop trailing spaces and NUL characters PDFium can emit."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()
