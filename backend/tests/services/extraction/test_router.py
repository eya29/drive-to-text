"""ExtractionRouter with a fake OCR engine: which extractor each kind of content goes to."""

from collections.abc import Sequence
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
from tests.pdf_factory import make_pdf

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
    result = router.extract(make_pdf(["Invoice 2026-001", "Total due"]), LANGUAGES)

    assert result.kind is FileKind.PDF
    assert result.method is ExtractionMethod.PDF_PARSER
    assert result.pages == (
        PageText(index=0, method=ExtractionMethod.PDF_PARSER, text="Invoice 2026-001"),
        PageText(index=1, method=ExtractionMethod.PDF_PARSER, text="Total due"),
    )
    assert result.text == "Invoice 2026-001\n\nTotal due"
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
