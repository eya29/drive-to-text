"""ExtractionRouter with a fake OCR engine: which extractor each kind of content goes to."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import pytest
from PIL import Image

from app.services.extraction.errors import (
    CorruptPdfError,
    ExtractionError,
    ImageTooLargeError,
    OcrTimeoutError,
    UnsupportedFileError,
)
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.router import NO_TEXT_WARNING, ExtractionRouter
from app.services.extraction.sniff import FileKind
from tests.image_factory import encode
from tests.pdf_factory import ImagePage, make_pdf

LANGUAGES = (OcrLanguage.FRENCH, OcrLanguage.ENGLISH)


@dataclass
class FakeOcrEngine:
    """Answers every call with `text`, or raises `error`; records what it was given."""

    text: str = "recognised text"
    error: ExtractionError | None = None
    calls: list[tuple[Image.Image, tuple[OcrLanguage, ...]]] = field(default_factory=list)

    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> str:
        self.calls.append((image, tuple(languages)))
        if self.error is not None:
            raise self.error
        return self.text


@dataclass
class FakeClock:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


@dataclass
class SlowOcrEngine(FakeOcrEngine):
    """Moves the clock forward by `seconds_per_page` for each page it reads."""

    clock: FakeClock = field(default_factory=FakeClock)
    seconds_per_page: float = 10.0

    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> str:
        self.clock.now += self.seconds_per_page
        return super().recognise(image, languages)


@pytest.fixture
def ocr() -> FakeOcrEngine:
    return FakeOcrEngine()


@pytest.fixture
def router(ocr: FakeOcrEngine) -> ExtractionRouter:
    return ExtractionRouter(ocr)


def _png(size: tuple[int, int] = (40, 20)) -> bytes:
    return encode(Image.new("RGB", size, "white"), "PNG")


def test_native_pdf_is_read_from_its_text_layer_without_ocr(
    router: ExtractionRouter, ocr: FakeOcrEngine
) -> None:
    first, second = "Invoice 2026-001 for Acme", "Total amount due: 1250.00 EUR"

    result = router.extract(make_pdf([first, second]), LANGUAGES)

    assert result.kind is FileKind.PDF
    assert result.method is ExtractionMethod.PDF_PARSER
    assert result.pages == (
        PageText(index=0, method=ExtractionMethod.PDF_PARSER, text=first),
        PageText(index=1, method=ExtractionMethod.PDF_PARSER, text=second),
    )
    assert result.text == f"{first}\n\n{second}"
    assert result.warnings == ()
    assert ocr.calls == []


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (_png(), FileKind.PNG),
        (encode(Image.new("RGB", (40, 20), "white"), "JPEG"), FileKind.JPEG),
    ],
)
def test_image_goes_to_ocr_with_the_requested_languages(
    router: ExtractionRouter, ocr: FakeOcrEngine, content: bytes, kind: FileKind
) -> None:
    result = router.extract(content, LANGUAGES)

    assert result.kind is kind
    assert result.method is ExtractionMethod.OCR
    assert result.pages == (PageText(index=0, method=ExtractionMethod.OCR, text="recognised text"),)
    [(image, languages)] = ocr.calls
    assert (image.size, languages) == ((40, 20), LANGUAGES)


def test_image_is_prepared_before_ocr(router: ExtractionRouter, ocr: FakeOcrEngine) -> None:
    transparent = encode(Image.new("RGBA", (10, 10), (0, 0, 0, 0)), "PNG")

    router.extract(transparent, LANGUAGES)

    [(image, _)] = ocr.calls
    assert image.mode == "RGB"  # laid on white by load_image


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
    router: ExtractionRouter, ocr: FakeOcrEngine, content: bytes
) -> None:
    with pytest.raises(UnsupportedFileError, match="not a real PDF, PNG or JPEG"):
        router.extract(content, LANGUAGES)

    assert ocr.calls == []


def test_pdf_without_text_is_done_with_a_warning(ocr: FakeOcrEngine) -> None:
    ocr.text = ""

    result = ExtractionRouter(ocr).extract(make_pdf([None]), LANGUAGES)

    assert result.text == ""
    assert result.warnings == (NO_TEXT_WARNING,)


def test_image_without_text_is_done_with_a_warning(ocr: FakeOcrEngine) -> None:
    ocr.text = ""

    result = ExtractionRouter(ocr).extract(_png(), LANGUAGES)

    assert result.text == ""
    assert result.warnings == (NO_TEXT_WARNING,)


def test_unreadable_pdf_error_reaches_the_caller(router: ExtractionRouter) -> None:
    with pytest.raises(CorruptPdfError):
        router.extract(b"%PDF-1.7\nnot a real pdf", LANGUAGES)


def test_ocr_error_reaches_the_caller(ocr: FakeOcrEngine) -> None:
    ocr.error = OcrTimeoutError(60)

    with pytest.raises(OcrTimeoutError):
        ExtractionRouter(ocr).extract(_png(), LANGUAGES)


def test_image_pixel_limit_is_configurable(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, max_image_pixels=100)

    with pytest.raises(ImageTooLargeError):
        router.extract(_png((20, 20)), LANGUAGES)

    assert ocr.calls == []


def test_requires_at_least_one_language(router: ExtractionRouter) -> None:
    with pytest.raises(ValueError, match="at least one OCR language"):
        router.extract(_png(), [])


# --- scanned PDF pages ------------------------------------------------------------


def _scan() -> Image.Image:
    return Image.new("L", (60, 80), "white")


def test_scanned_pdf_goes_to_ocr_page_by_page(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, ocr_dpi=72)

    result = router.extract(make_pdf([_scan(), _scan()]), LANGUAGES)

    assert result.method is ExtractionMethod.OCR
    assert [(page.index, page.method) for page in result.pages] == [
        (0, ExtractionMethod.OCR),
        (1, ExtractionMethod.OCR),
    ]
    # Each page is rendered at the OCR resolution: US Letter at 72 dpi is 612 x 792 pixels.
    assert [(image.size, languages) for image, languages in ocr.calls] == [
        ((612, 792), LANGUAGES),
        ((612, 792), LANGUAGES),
    ]


def test_mixed_pdf_sends_only_its_scanned_pages_to_ocr(
    router: ExtractionRouter, ocr: FakeOcrEngine
) -> None:
    pdf = make_pdf(["Typed cover page of the report", _scan(), "Typed closing page of the report"])

    result = router.extract(pdf, LANGUAGES)

    assert result.method is ExtractionMethod.PDF_PARSER_AND_OCR
    assert result.pages == (
        PageText(0, ExtractionMethod.PDF_PARSER, "Typed cover page of the report"),
        PageText(1, ExtractionMethod.OCR, "recognised text"),
        PageText(2, ExtractionMethod.PDF_PARSER, "Typed closing page of the report"),
    )
    assert len(ocr.calls) == 1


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
    router: ExtractionRouter, page_text: str, method: ExtractionMethod
) -> None:
    result = router.extract(make_pdf([page_text]), LANGUAGES)

    assert result.pages[0].method is method


def _visible_text(chars: int) -> str:
    """A line of real text with exactly `chars` visible characters."""
    return " ".join("a" * chars)


@pytest.mark.parametrize(
    ("page", "method"),
    [
        pytest.param(
            ImagePage(_scan(), text="Scanned with CamScanner"),
            ExtractionMethod.OCR,
            id="scan-with-a-watermark",
        ),
        pytest.param(
            ImagePage(_scan(), text="Scanned with CamScanner", form_depth=2),
            ExtractionMethod.OCR,
            id="scan-inside-forms-with-a-watermark",
        ),
        pytest.param(
            ImagePage(_scan(), text=_visible_text(199)),
            ExtractionMethod.OCR,
            id="scan-with-199-chars-of-text",
        ),
        pytest.param(
            ImagePage(_scan(), text=_visible_text(200)),
            ExtractionMethod.PDF_PARSER,
            id="searchable-scan-with-200-chars",
        ),
        pytest.param(
            ImagePage(_scan(), boxes=((0, 0, 612, 600),), text="A typed caption under a photo"),
            ExtractionMethod.PDF_PARSER,
            id="photo-covering-76-percent",
        ),
        pytest.param(
            ImagePage(_scan(), boxes=((500, 700, 100, 80),), text="Company letter with a logo"),
            ExtractionMethod.PDF_PARSER,
            id="small-logo",
        ),
    ],
)
def test_page_mostly_covered_by_an_image_goes_to_ocr_unless_its_text_is_long(
    router: ExtractionRouter, page: ImagePage, method: ExtractionMethod
) -> None:
    result = router.extract(make_pdf([page]), LANGUAGES)

    assert result.pages[0].method is method


def test_long_scanned_pdf_stops_ocr_at_the_page_cap_and_says_so(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, max_ocr_pages=2)
    pdf = make_pdf([_scan(), _scan(), "A typed page after the cap is still read", _scan(), _scan()])

    result = router.extract(pdf, LANGUAGES)

    assert len(ocr.calls) == 2
    assert [(page.index, page.method) for page in result.pages] == [
        (0, ExtractionMethod.OCR),
        (1, ExtractionMethod.OCR),
        (2, ExtractionMethod.PDF_PARSER),
    ]
    assert result.warnings == (
        "Only the first 2 scanned pages were read: 2 more, from page 4, were skipped. "
        "Split the PDF into smaller files to read them.",
    )


def test_long_pdf_is_read_up_to_the_page_cap_and_says_so(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, max_pdf_pages=2)
    pdf = make_pdf([f"Typed page number {number} of the report" for number in range(1, 6)])

    result = router.extract(pdf, LANGUAGES)

    assert [page.index for page in result.pages] == [0, 1]
    assert result.warnings == (
        "This PDF has 5 pages: only the first 2 were read. "
        "Split the PDF into smaller files to read the rest.",
    )


def test_pdf_at_the_page_cap_is_read_whole_without_a_warning(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, max_pdf_pages=2)
    pdf = make_pdf(["Typed first page of the report", "Typed second page of the report"])

    result = router.extract(pdf, LANGUAGES)

    assert len(result.pages) == 2
    assert result.warnings == ()


def test_scanned_page_is_rendered_within_the_pixel_limit(ocr: FakeOcrEngine) -> None:
    router = ExtractionRouter(ocr, max_image_pixels=10_000)

    router.extract(make_pdf([_scan()]), LANGUAGES)

    [(image, _)] = ocr.calls
    assert image.width * image.height <= 10_000


def test_ocr_error_on_a_scanned_page_reaches_the_caller(ocr: FakeOcrEngine) -> None:
    ocr.error = OcrTimeoutError(60)

    with pytest.raises(OcrTimeoutError):
        ExtractionRouter(ocr).extract(
            make_pdf(["Typed first page of the file", _scan()]), LANGUAGES
        )


def _slow_router(time_limit_seconds: float) -> tuple[ExtractionRouter, SlowOcrEngine]:
    ocr = SlowOcrEngine(seconds_per_page=10)
    router = ExtractionRouter(ocr, time_limit_seconds=time_limit_seconds, clock=ocr.clock)
    return router, ocr


def test_pdf_stops_at_the_time_limit_and_keeps_the_pages_read() -> None:
    router, ocr = _slow_router(time_limit_seconds=25)

    result = router.extract(make_pdf([_scan()] * 5), LANGUAGES)

    # 10 seconds per page: pages 1 to 3 start before the limit, page 4 would start after it.
    assert [page.index for page in result.pages] == [0, 1, 2]
    assert len(ocr.calls) == 3
    assert result.warnings == (
        "Reading stopped at the 25-second limit for one file: pages 4 to 5 were not read. "
        "Split the PDF into smaller files to read them.",
    )


def test_time_limit_warning_names_a_single_unread_page() -> None:
    router, _ = _slow_router(time_limit_seconds=25)

    result = router.extract(make_pdf([_scan()] * 4), LANGUAGES)

    assert result.warnings == (
        "Reading stopped at the 25-second limit for one file: page 4 was not read. "
        "Split the PDF into smaller files to read them.",
    )


def test_pdf_read_within_the_time_limit_has_no_warning() -> None:
    router, _ = _slow_router(time_limit_seconds=31)

    result = router.extract(make_pdf([_scan()] * 3), LANGUAGES)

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
    ocr: FakeOcrEngine, build: Callable[[FakeOcrEngine], ExtractionRouter], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        build(ocr)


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
