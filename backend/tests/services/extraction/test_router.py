"""ExtractionRouter with the real PDFium and Tesseract: which pages go to OCR, and the limits.

Scanned pages are images drawn in code, placed on a page with no text layer. Tests that read
text look for keywords, as OCR output can vary slightly between Tesseract versions. Tests
that only check how a page was read render it at 72 dpi, which keeps them fast.
"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from PIL import Image

from app.services.extraction.errors import (
    CorruptPdfError,
    ImageTooLargeError,
    OcrTimeoutError,
    UnsupportedFileError,
)
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.router import NO_TEXT_WARNING, ExtractionRouter
from app.services.extraction.sniff import FileKind
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.image_factory import encode, text_image
from tests.ocr_support import requires_tesseract, requires_text_shaping
from tests.pdf_factory import ImagePage, make_pdf

ENGLISH, FRENCH, ARABIC = OcrLanguage.ENGLISH, OcrLanguage.FRENCH, OcrLanguage.ARABIC
# Enough to tell a page with text from a blank one, and much faster than the default 300.
FAST_OCR_DPI = 72
# A US Letter page scanned at 200 dpi.
SCAN_SIZE = (1700, 2200)
SCAN_MARGIN = (100, 150)


@pytest.fixture
def router() -> ExtractionRouter:
    """Reads scanned pages at the app's resolution, for the tests that check the text."""
    return ExtractionRouter(TesseractOcrEngine())


@pytest.fixture
def fast_router() -> ExtractionRouter:
    """For the tests that only check which pages were read and how."""
    return ExtractionRouter(TesseractOcrEngine(), ocr_dpi=FAST_OCR_DPI)


def _scanned_page(lines: list[str]) -> Image.Image:
    """A white page with the text near the top, like a scanned letter."""
    page = Image.new("L", SCAN_SIZE, "white")
    page.paste(text_image(lines), SCAN_MARGIN)
    return page


def _blank_scan() -> Image.Image:
    return Image.new("L", (60, 80), "white")


def _blank_png() -> bytes:
    return encode(Image.new("RGB", (40, 20), "white"), "PNG")


def _methods(result: ExtractionResult) -> list[ExtractionMethod]:
    return [page.method for page in result.pages]


# --- what goes where ----------------------------------------------------------------


def test_native_pdf_is_read_from_its_text_layer(router: ExtractionRouter) -> None:
    first, second = "Invoice 2026-001 for Acme", "Total amount due: 1250.00 EUR"

    result = router.extract(make_pdf([first, second]), [ENGLISH])

    assert result.kind is FileKind.PDF
    assert result.method is ExtractionMethod.PDF_PARSER
    assert result.pages == (
        PageText(index=0, method=ExtractionMethod.PDF_PARSER, text=first),
        PageText(index=1, method=ExtractionMethod.PDF_PARSER, text=second),
    )
    assert result.text == f"{first}\n\n{second}"
    assert result.warnings == ()


@requires_tesseract
@pytest.mark.parametrize(("image_format", "kind"), [("PNG", FileKind.PNG), ("JPEG", FileKind.JPEG)])
def test_image_is_read_with_ocr(
    router: ExtractionRouter, image_format: str, kind: FileKind
) -> None:
    content = encode(text_image(["Invoice number 2026"], mode="RGB"), image_format)

    result = router.extract(content, [ENGLISH])

    assert (result.kind, result.method) == (kind, ExtractionMethod.OCR)
    assert "Invoice" in result.text


@requires_tesseract
def test_scanned_pdf_is_read_with_ocr(router: ExtractionRouter) -> None:
    pdf = make_pdf([_scanned_page(["Scanned invoice", "Total amount paid"])])

    result = router.extract(pdf, [ENGLISH])

    assert result.method is ExtractionMethod.OCR
    for keyword in ("Scanned", "invoice", "Total", "paid"):
        assert keyword in result.text


@requires_tesseract
def test_mixed_pdf_keeps_the_text_layer_and_reads_only_the_scan(router: ExtractionRouter) -> None:
    pdf = make_pdf(
        [
            "Rapport annuel de la société, page dactylographiée",
            _scanned_page(["Annexe numérisée", "Facture réglée"]),
            "Page de conclusion du rapport annuel",
        ]
    )

    result = router.extract(pdf, [FRENCH])

    assert result.method is ExtractionMethod.PDF_PARSER_AND_OCR
    assert _methods(result) == [
        ExtractionMethod.PDF_PARSER,
        ExtractionMethod.OCR,
        ExtractionMethod.PDF_PARSER,
    ]
    assert result.pages[0].text == "Rapport annuel de la société, page dactylographiée"
    for keyword in ("Annexe", "numérisée", "Facture", "réglée"):
        assert keyword in result.pages[1].text


@requires_tesseract
def test_scan_with_a_scanner_watermark_is_still_read_with_ocr(router: ExtractionRouter) -> None:
    page = ImagePage(
        _scanned_page(["Contrat de location", "Loyer mensuel"]), text="Scanned with CamScanner"
    )

    result = router.extract(make_pdf([page]), [FRENCH])

    assert result.method is ExtractionMethod.OCR
    for keyword in ("Contrat", "location", "Loyer", "mensuel"):
        assert keyword in result.text


@requires_tesseract
@requires_text_shaping
def test_scanned_arabic_page_is_read_with_all_languages_selected(router: ExtractionRouter) -> None:
    pdf = make_pdf([_scanned_page(["مرحبا بالعالم", "الفاتورة رقم مدفوعة"])])

    result = router.extract(pdf, [ARABIC, FRENCH, ENGLISH])

    for keyword in ("مرحبا", "الفاتورة", "مدفوعة"):
        assert keyword in result.text


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00mif1avif", id="avif-named-png"),
        pytest.param(b"PK\x03\x04\x14\x00\x06\x00", id="docx"),
        pytest.param(b"GIF89a\x01\x00\x01\x00", id="gif"),
        pytest.param(b"<!DOCTYPE html><html>Sign in</html>", id="html-error-page"),
        pytest.param(b"", id="empty"),
    ],
)
def test_content_that_is_not_pdf_png_or_jpeg_is_refused(
    router: ExtractionRouter, content: bytes
) -> None:
    with pytest.raises(UnsupportedFileError, match="not a real PDF, PNG or JPEG"):
        router.extract(content, [ENGLISH])


@requires_tesseract
@pytest.mark.parametrize(
    "content",
    [
        pytest.param(make_pdf([Image.new("L", SCAN_SIZE, "white")]), id="blank-scanned-pdf"),
        pytest.param(_blank_png(), id="blank-image"),
    ],
)
def test_a_file_without_text_is_done_with_a_warning(
    fast_router: ExtractionRouter, content: bytes
) -> None:
    result = fast_router.extract(content, [ENGLISH])

    assert result.text == ""
    assert result.warnings == (NO_TEXT_WARNING,)


# --- when a page counts as scanned ----------------------------------------------------


@requires_tesseract
@pytest.mark.parametrize(
    ("page_text", "method"),
    [
        pytest.param("Page 2", ExtractionMethod.OCR, id="page-number-only"),
        pytest.param("a" * 19, ExtractionMethod.OCR, id="19-chars"),
        pytest.param("a" * 20, ExtractionMethod.PDF_PARSER, id="20-chars"),
        pytest.param("a b c d e f g h i j k l m n o p q r s", ExtractionMethod.OCR, id="spaces"),
    ],
)
def test_page_needs_enough_visible_text_to_skip_ocr(
    fast_router: ExtractionRouter, page_text: str, method: ExtractionMethod
) -> None:
    result = fast_router.extract(make_pdf([page_text]), [ENGLISH])

    assert result.pages[0].method is method


def _visible_text(chars: int) -> str:
    """A line of real text with exactly `chars` visible characters."""
    return " ".join("a" * chars)


@requires_tesseract
@pytest.mark.parametrize(
    ("page", "method"),
    [
        pytest.param(
            ImagePage(_blank_scan(), text="Scanned with CamScanner", form_depth=2),
            ExtractionMethod.OCR,
            id="scan-inside-forms-with-a-watermark",
        ),
        pytest.param(
            ImagePage(_blank_scan(), text=_visible_text(199)),
            ExtractionMethod.OCR,
            id="scan-with-199-chars-of-text",
        ),
        pytest.param(
            ImagePage(_blank_scan(), text=_visible_text(200)),
            ExtractionMethod.PDF_PARSER,
            id="searchable-scan-with-200-chars",
        ),
        pytest.param(
            ImagePage(
                _blank_scan(), boxes=((0, 0, 612, 600),), text="A typed caption under a photo"
            ),
            ExtractionMethod.PDF_PARSER,
            id="photo-covering-76-percent",
        ),
        pytest.param(
            ImagePage(
                _blank_scan(), boxes=((500, 700, 100, 80),), text="Company letter with a logo"
            ),
            ExtractionMethod.PDF_PARSER,
            id="small-logo",
        ),
    ],
)
def test_page_mostly_covered_by_an_image_goes_to_ocr_unless_its_text_is_long(
    fast_router: ExtractionRouter, page: ImagePage, method: ExtractionMethod
) -> None:
    result = fast_router.extract(make_pdf([page]), [ENGLISH])

    assert result.pages[0].method is method


# --- errors -----------------------------------------------------------------------------


def test_unreadable_pdf_error_reaches_the_caller(router: ExtractionRouter) -> None:
    with pytest.raises(CorruptPdfError):
        router.extract(b"%PDF-1.7\nnot a real pdf", [ENGLISH])


@requires_tesseract
@pytest.mark.parametrize(
    "content",
    [
        pytest.param(_blank_png(), id="image"),
        pytest.param(make_pdf(["Typed first page of the file", _blank_scan()]), id="scanned-page"),
    ],
)
def test_ocr_error_reaches_the_caller(content: bytes) -> None:
    router = ExtractionRouter(TesseractOcrEngine(timeout_seconds=0.001), ocr_dpi=FAST_OCR_DPI)

    with pytest.raises(OcrTimeoutError):
        router.extract(content, [ENGLISH])


def test_image_pixel_limit_is_configurable() -> None:
    router = ExtractionRouter(TesseractOcrEngine(), max_image_pixels=100)

    with pytest.raises(ImageTooLargeError):
        router.extract(encode(Image.new("RGB", (20, 20), "white"), "PNG"), [ENGLISH])


def test_requires_at_least_one_language(router: ExtractionRouter) -> None:
    with pytest.raises(ValueError, match="at least one OCR language"):
        router.extract(_blank_png(), [])


# --- limits -----------------------------------------------------------------------------


@requires_tesseract
def test_long_scanned_pdf_stops_ocr_at_the_page_cap_and_says_so() -> None:
    router = ExtractionRouter(TesseractOcrEngine(), ocr_dpi=FAST_OCR_DPI, max_ocr_pages=2)
    scan = _blank_scan()
    pdf = make_pdf([scan, scan, "A typed page after the cap is still read", scan, scan])

    result = router.extract(pdf, [ENGLISH])

    assert [(page.index, page.method) for page in result.pages] == [
        (0, ExtractionMethod.OCR),
        (1, ExtractionMethod.OCR),
        (2, ExtractionMethod.PDF_PARSER),
    ]
    assert result.warnings == (
        "Only the first 2 scanned pages were read: 2 more, from page 4, were skipped. "
        "Split the PDF into smaller files to read them.",
    )


def test_long_pdf_is_read_up_to_the_page_cap_and_says_so() -> None:
    router = ExtractionRouter(TesseractOcrEngine(), max_pdf_pages=2)
    pdf = make_pdf([f"Typed page number {number} of the report" for number in range(1, 6)])

    result = router.extract(pdf, [ENGLISH])

    assert [page.index for page in result.pages] == [0, 1]
    assert result.warnings == (
        "This PDF has 5 pages: only the first 2 were read. "
        "Split the PDF into smaller files to read the rest.",
    )


def test_pdf_at_the_page_cap_is_read_whole_without_a_warning() -> None:
    router = ExtractionRouter(TesseractOcrEngine(), max_pdf_pages=2)
    pdf = make_pdf(["Typed first page of the report", "Typed second page of the report"])

    result = router.extract(pdf, [ENGLISH])

    assert len(result.pages) == 2
    assert result.warnings == ()


@dataclass
class SlowPagesClock:
    """A clock that moves 10 seconds each time the router reads it: as if each page took 10 s.

    The router reads it once to set its deadline, then once before each page after the first.
    """

    now: float = 0.0
    seconds_per_page: float = 10.0

    def __call__(self) -> float:
        reading = self.now
        self.now += self.seconds_per_page
        return reading


def _typed_pages(count: int) -> bytes:
    return make_pdf([f"Typed page number {number} of the report" for number in range(1, count + 1)])


def _router_with_limit(time_limit_seconds: float) -> ExtractionRouter:
    return ExtractionRouter(
        TesseractOcrEngine(), time_limit_seconds=time_limit_seconds, clock=SlowPagesClock()
    )


def test_pdf_stops_at_the_time_limit_and_keeps_the_pages_read() -> None:
    result = _router_with_limit(25).extract(_typed_pages(5), [ENGLISH])

    # Pages 1 to 3 start before the 25-second limit, page 4 would start after it.
    assert [page.index for page in result.pages] == [0, 1, 2]
    assert result.warnings == (
        "Reading stopped at the 25-second limit for one PDF: pages 4 to 5 were not read. "
        "Split the PDF into smaller files to read them.",
    )


def test_time_limit_warning_names_a_single_unread_page() -> None:
    result = _router_with_limit(25).extract(_typed_pages(4), [ENGLISH])

    assert result.warnings == (
        "Reading stopped at the 25-second limit for one PDF: page 4 was not read. "
        "Split the PDF into smaller files to read them.",
    )


def test_pdf_read_within_the_time_limit_has_no_warning() -> None:
    result = _router_with_limit(31).extract(_typed_pages(3), [ENGLISH])

    assert len(result.pages) == 3
    assert result.warnings == ()


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda ocr: ExtractionRouter(ocr, max_ocr_pages=0), "max_ocr_pages must be at least 1"),
        (lambda ocr: ExtractionRouter(ocr, max_pdf_pages=0), "max_pdf_pages must be at least 1"),
        (
            lambda ocr: ExtractionRouter(ocr, time_limit_seconds=0),
            "time_limit_seconds must be positive",
        ),
    ],
)
def test_limits_that_would_read_nothing_are_refused(
    build: Callable[[TesseractOcrEngine], ExtractionRouter], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        build(TesseractOcrEngine())


# --- the result ---------------------------------------------------------------------


def _result(*pages: PageText) -> ExtractionResult:
    return ExtractionResult(kind=FileKind.PDF, pages=pages)


def test_result_method_combines_page_methods() -> None:
    parsed = PageText(index=0, method=ExtractionMethod.PDF_PARSER, text="a")
    scanned = PageText(index=1, method=ExtractionMethod.OCR, text="b")

    assert _result(parsed).method is ExtractionMethod.PDF_PARSER
    assert _result(scanned).method is ExtractionMethod.OCR
    assert _result(parsed, scanned).method is ExtractionMethod.PDF_PARSER_AND_OCR


def test_result_text_skips_empty_pages() -> None:
    result = _result(
        PageText(index=0, method=ExtractionMethod.PDF_PARSER, text="First"),
        PageText(index=1, method=ExtractionMethod.OCR, text=""),
        PageText(index=2, method=ExtractionMethod.PDF_PARSER, text="Third"),
    )

    assert result.text == "First\n\nThird"
