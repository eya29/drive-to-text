"""Decide how to read a file, then read it: the PDF text layer, OCR, or both page by page.

The decision comes from the file's content (its first bytes), never from its name or the
type Drive reports: a renamed file can't reach the wrong extractor.
"""

from collections.abc import Sequence

from app.services.extraction.errors import UnsupportedFileError
from app.services.extraction.images import MAX_IMAGE_PIXELS, load_image
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrEngine, OcrLanguage
from app.services.extraction.pdf import PdfPageText, extract_text_layer, render_page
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

NO_TEXT_WARNING = (
    "No text was found in this file. If it does contain text, check that the scan is sharp "
    "and that the right OCR languages are selected."
)


class ExtractionRouter:
    """Reads a file's text with the right extractor for its content.

    Blocking and CPU-bound: call `extract` from a worker thread, not from the event loop.
    """

    def __init__(
        self,
        ocr: OcrEngine,
        *,
        ocr_dpi: int = OCR_DPI,
        scanned_page_min_chars: int = SCANNED_PAGE_MIN_CHARS,
        max_ocr_pages: int = MAX_OCR_PAGES,
        max_image_pixels: int = MAX_IMAGE_PIXELS,
    ) -> None:
        if max_ocr_pages < 1:
            raise ValueError("max_ocr_pages must be at least 1")
        self._ocr = ocr
        self._ocr_dpi = ocr_dpi
        self._scanned_page_min_chars = scanned_page_min_chars
        self._max_ocr_pages = max_ocr_pages
        self._max_image_pixels = max_image_pixels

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
                pages, warnings = self._read_image(content, languages), []
            case None:
                raise UnsupportedFileError()
        if not any(page.text for page in pages):
            warnings.append(NO_TEXT_WARNING)
        return ExtractionResult(kind=kind, pages=tuple(pages), warnings=tuple(warnings))

    def _read_pdf(
        self, content: bytes, languages: Sequence[OcrLanguage]
    ) -> tuple[list[PageText], list[str]]:
        """Read each page from its text layer, or with OCR when it has none (a scanned page)."""
        pages: list[PageText] = []
        skipped: list[int] = []
        ocr_pages = 0
        for page in extract_text_layer(content, measure_coverage=self._may_be_watermarked_scan):
            if not self._needs_ocr(page):
                pages.append(
                    PageText(index=page.index, method=ExtractionMethod.PDF_PARSER, text=page.text)
                )
            elif ocr_pages < self._max_ocr_pages:
                ocr_pages += 1
                text = self._ocr_page(content, page.index, languages)
                pages.append(PageText(index=page.index, method=ExtractionMethod.OCR, text=text))
            else:
                skipped.append(page.index)
        warnings = [self._skipped_pages_warning(skipped)] if skipped else []
        return pages, warnings

    def _needs_ocr(self, page: PdfPageText) -> bool:
        """True for a page with no real text layer: a scanned or blank page."""
        if _visible_chars(page.text) < self._scanned_page_min_chars:
            return True
        coverage = page.image_coverage
        return self._may_be_watermarked_scan(page.text) and (
            coverage is not None and coverage >= SCAN_IMAGE_MIN_COVERAGE
        )

    def _may_be_watermarked_scan(self, text: str) -> bool:
        """True when the page's text is too short to rule out a scan with a line added on top."""
        return self._scanned_page_min_chars <= _visible_chars(text) < SCAN_OVERLAY_MAX_CHARS

    def _ocr_page(self, content: bytes, index: int, languages: Sequence[OcrLanguage]) -> str:
        image = render_page(content, index, dpi=self._ocr_dpi, max_pixels=self._max_image_pixels)
        return self._ocr.recognise(image, languages)

    def _skipped_pages_warning(self, skipped: Sequence[int]) -> str:
        first_page = skipped[0] + 1
        return (
            f"Only the first {self._max_ocr_pages} scanned pages were read: {len(skipped)} more, "
            f"from page {first_page}, were skipped. Split the PDF into smaller files to read them."
        )

    def _read_image(self, content: bytes, languages: Sequence[OcrLanguage]) -> list[PageText]:
        image = load_image(content, max_pixels=self._max_image_pixels)
        text = self._ocr.recognise(image, languages)
        return [PageText(index=0, method=ExtractionMethod.OCR, text=text)]


def _visible_chars(text: str) -> int:
    return sum(not char.isspace() for char in text)
