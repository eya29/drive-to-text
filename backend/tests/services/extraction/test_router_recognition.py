"""The router with the real PDFium and Tesseract, on native, scanned and mixed PDFs.

Scanned pages are images of text drawn in code, placed on a page with no text layer.
Tests look for keywords, as OCR output can vary slightly between Tesseract versions.
"""

import pytest
from PIL import Image

from app.services.extraction.models import ExtractionMethod
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.router import ExtractionRouter
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.image_factory import text_image
from tests.ocr_support import requires_tesseract, requires_text_shaping
from tests.pdf_factory import ImagePage, make_pdf

pytestmark = requires_tesseract

# A US Letter page scanned at 200 dpi.
SCAN_SIZE = (1700, 2200)
SCAN_MARGIN = (100, 150)


def _scanned_page(lines: list[str]) -> Image.Image:
    """A white page with the text near the top, like a scanned letter."""
    page = Image.new("L", SCAN_SIZE, "white")
    page.paste(text_image(lines), SCAN_MARGIN)
    return page


@pytest.fixture
def router() -> ExtractionRouter:
    return ExtractionRouter(TesseractOcrEngine())


def test_scanned_pdf_is_read_with_ocr(router: ExtractionRouter) -> None:
    pdf = make_pdf([_scanned_page(["Scanned invoice", "Total amount paid"])])

    result = router.extract(pdf, [OcrLanguage.ENGLISH])

    assert result.method is ExtractionMethod.OCR
    for keyword in ("Scanned", "invoice", "Total", "paid"):
        assert keyword in result.text


def test_mixed_pdf_keeps_the_text_layer_and_reads_the_scan(router: ExtractionRouter) -> None:
    pdf = make_pdf(
        [
            "Rapport annuel de la société, page dactylographiée",
            _scanned_page(["Annexe numérisée", "Facture réglée"]),
        ]
    )

    result = router.extract(pdf, [OcrLanguage.FRENCH])

    assert result.method is ExtractionMethod.PDF_PARSER_AND_OCR
    assert result.pages[0].text == "Rapport annuel de la société, page dactylographiée"
    for keyword in ("Annexe", "numérisée", "Facture", "réglée"):
        assert keyword in result.pages[1].text


def test_scan_with_a_scanner_watermark_is_still_read_with_ocr(router: ExtractionRouter) -> None:
    page = ImagePage(
        _scanned_page(["Contrat de location", "Loyer mensuel"]), text="Scanned with CamScanner"
    )

    result = router.extract(make_pdf([page]), [OcrLanguage.FRENCH])

    assert result.method is ExtractionMethod.OCR
    for keyword in ("Contrat", "location", "Loyer", "mensuel"):
        assert keyword in result.text


@requires_text_shaping
def test_scanned_arabic_page_is_read_with_all_languages_selected(
    router: ExtractionRouter,
) -> None:
    pdf = make_pdf([_scanned_page(["مرحبا بالعالم", "الفاتورة رقم مدفوعة"])])

    result = router.extract(pdf, [OcrLanguage.ARABIC, OcrLanguage.FRENCH, OcrLanguage.ENGLISH])

    for keyword in ("مرحبا", "الفاتورة", "مدفوعة"):
        assert keyword in result.text


def test_blank_scanned_page_gives_a_warning_not_an_error(router: ExtractionRouter) -> None:
    result = router.extract(make_pdf([Image.new("L", SCAN_SIZE, "white")]), [OcrLanguage.ENGLISH])

    assert result.text == ""
    assert len(result.warnings) == 1
