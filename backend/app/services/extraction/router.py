"""Decide how to read a file, then read it: the PDF text layer, OCR, or both page by page.

The decision comes from the file's content (its first bytes), never from its name or the
type Drive reports: a renamed file can't reach the wrong extractor.
"""

import time
from collections.abc import Callable, Sequence

from app.services.extraction.errors import UnsupportedFileError
from app.services.extraction.images import MAX_IMAGE_PIXELS, load_image
from app.services.extraction.language_check import CheckedText, ocr_warnings, recognise_checked
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrEngine, OcrLanguage
from app.services.extraction.pdf import PdfReader
from app.services.extraction.sniff import FileKind, detect_file_kind

# A page with fewer visible characters than this has no real text layer: a scan, perhaps
# with a page number or a stamp added as text. It goes to OCR.
SCANNED_PAGE_MIN_CHARS = 20
# A page mostly covered by an image is a scan. Scanner apps often add a line of real text on
# top ("Scanned with CamScanner", a date, a page number), which can pass the threshold above
# and would hide the whole scan. Such a page still goes to OCR while its text layer stays
# this short. A searchable scan carries the full page as hidden text, so it keeps its layer.
SCAN_IMAGE_MIN_COVERAGE = 0.8
SCAN_OVERLAY_MAX_CHARS = 200
# Tesseract reads best at about 300 dpi; lower loses small print, higher only costs time.
OCR_DPI = 300
# OCR takes about a second per page: a long scanned PDF must not hold a worker for minutes.
MAX_OCR_PAGES = 30
# Reading a text layer takes milliseconds per page, but a PDF with tens of thousands of pages
# would still hold a worker and fill the results with text no one reads in this app.
MAX_PDF_PAGES = 500
# Time budget for one PDF. Checked between pages, so a page already started (one OCR call,
# itself limited by Tesseract's own timeout) can finish past it, and the pages read are kept.
MAX_SECONDS_PER_PDF = 120.0

NO_TEXT_WARNING = (
    "No text was found in this file. If it does contain text, check that the scan is sharp "
    "and that the right OCR languages are selected."
)


class ExtractionRouter:
    """Reads a file's text with the right extractor for its content.

    Blocking and CPU-bound: call `extract` from a worker thread, not from the event loop.
    `clock` returns seconds (time.monotonic by default); tests pass a fake one.
    """

    def __init__(
        self,
        ocr: OcrEngine,
        *,
        ocr_dpi: int = OCR_DPI,
        scanned_page_min_chars: int = SCANNED_PAGE_MIN_CHARS,
        max_ocr_pages: int = MAX_OCR_PAGES,
        max_pdf_pages: int = MAX_PDF_PAGES,
        max_image_pixels: int = MAX_IMAGE_PIXELS,
        time_limit_seconds: float = MAX_SECONDS_PER_PDF,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_ocr_pages < 1:
            raise ValueError("max_ocr_pages must be at least 1")
        if max_pdf_pages < 1:
            raise ValueError("max_pdf_pages must be at least 1")
        if time_limit_seconds <= 0:
            raise ValueError("time_limit_seconds must be positive")
        self._ocr = ocr
        self._ocr_dpi = ocr_dpi
        self._scanned_page_min_chars = scanned_page_min_chars
        self._max_ocr_pages = max_ocr_pages
        self._max_pdf_pages = max_pdf_pages
        self._max_image_pixels = max_image_pixels
        self._time_limit_seconds = time_limit_seconds
        self._clock = clock

    def extract(self, content: bytes, languages: Sequence[OcrLanguage]) -> ExtractionResult:
        """Return the text of every page and how it was read.

        `languages` are used for OCR. Raises an ExtractionError subclass, with a message for
        the user, when the file can't be read. A file with no text is not an error: its
        result carries a warning instead.
        """
        if not languages:
            raise ValueError("at least one OCR language is required")
        kind = detect_file_kind(content)
        match kind:
            case FileKind.PDF:
                pages, warnings = self._read_pdf(content, languages)
            case FileKind.PNG | FileKind.JPEG:
                pages, warnings = self._read_image(content, languages)
            case None:
                raise UnsupportedFileError()
        if not any(page.text for page in pages):
            warnings.append(NO_TEXT_WARNING)
        return ExtractionResult(kind=kind, pages=tuple(pages), warnings=tuple(warnings))

    def _read_pdf(
        self, content: bytes, languages: Sequence[OcrLanguage]
    ) -> tuple[list[PageText], list[str]]:
        """Read each page from its text layer, or with OCR when it has none (a scanned page).

        Stops at the time limit and keeps the pages already read.
        """
        deadline = self._clock() + self._time_limit_seconds
        pages: list[PageText] = []
        warnings: list[str] = []
        ocr_results: list[tuple[int, CheckedText]] = []
        skipped: list[int] = []
        ocr_pages = 0
        with PdfReader(content) as pdf:
            if pdf.page_count > self._max_pdf_pages:
                warnings.append(self._page_cap_warning(pdf.page_count))
            page_count = min(pdf.page_count, self._max_pdf_pages)
            for index in range(page_count):
                # The first page is always read, even when opening the file used up the time:
                # a result always has at least one page.
                if index > 0 and self._clock() >= deadline:
                    warnings.append(self._time_limit_warning(index, page_count))
                    break
                text = pdf.page_text(index)
                if not self._needs_ocr(pdf, index, text):
                    pages.append(
                        PageText(index=index, method=ExtractionMethod.PDF_PARSER, text=text)
                    )
                elif ocr_pages < self._max_ocr_pages:
                    ocr_pages += 1
                    checked = self._ocr_page(pdf, index, languages)
                    ocr_results.append((index, checked))
                    pages.append(
                        PageText(index=index, method=ExtractionMethod.OCR, text=checked.text)
                    )
                else:
                    skipped.append(index)
        if skipped:
            warnings.append(self._skipped_pages_warning(skipped))
        warnings.extend(ocr_warnings(ocr_results, languages, paged=True))
        return pages, warnings

    def _needs_ocr(self, pdf: PdfReader, index: int, text: str) -> bool:
        """True for a page with no real text layer: a scanned or blank page."""
        visible_chars = _visible_chars(text)
        if visible_chars < self._scanned_page_min_chars:
            return True
        if visible_chars >= SCAN_OVERLAY_MAX_CHARS:
            return False
        # Short text: maybe a scan with a line added on top. Only then is the coverage worth
        # measuring, as it is slow on drawings made of many shapes.
        return pdf.image_coverage(index) >= SCAN_IMAGE_MIN_COVERAGE

    def _ocr_page(
        self, pdf: PdfReader, index: int, languages: Sequence[OcrLanguage]
    ) -> CheckedText:
        image = pdf.render_page(index, dpi=self._ocr_dpi, max_pixels=self._max_image_pixels)
        return recognise_checked(self._ocr, image, languages)

    def _page_cap_warning(self, page_count: int) -> str:
        return (
            f"This PDF has {page_count} pages: only the first {self._max_pdf_pages} were read. "
            "Split the PDF into smaller files to read the rest."
        )

    def _time_limit_warning(self, first_unread: int, page_count: int) -> str:
        first_page, last_page = first_unread + 1, page_count
        unread = (
            f"page {first_page} was"
            if first_page == last_page
            else f"pages {first_page} to {last_page} were"
        )
        return (
            f"Reading stopped at the {self._time_limit_seconds:g}-second limit for one PDF: "
            f"{unread} not read. Split the PDF into smaller files to read them."
        )

    def _skipped_pages_warning(self, skipped: Sequence[int]) -> str:
        first_page = skipped[0] + 1
        return (
            f"Only the first {self._max_ocr_pages} scanned pages were read: {len(skipped)} more, "
            f"from page {first_page}, were skipped. Split the PDF into smaller files to read them."
        )

    def _read_image(
        self, content: bytes, languages: Sequence[OcrLanguage]
    ) -> tuple[list[PageText], list[str]]:
        image = load_image(content, max_pixels=self._max_image_pixels)
        checked = recognise_checked(self._ocr, image, languages)
        page = PageText(index=0, method=ExtractionMethod.OCR, text=checked.text)
        return [page], ocr_warnings([(0, checked)], languages, paged=False)


def _visible_chars(text: str) -> int:
    return sum(not char.isspace() for char in text)
