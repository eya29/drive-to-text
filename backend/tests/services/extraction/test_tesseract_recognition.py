"""The real Tesseract on images drawn in code, in English, French and Arabic.

OCR output can vary slightly between Tesseract versions, so the tests look for keywords
instead of comparing the whole text.
"""

import pytest
from PIL import Image

from app.services.extraction.images import load_image
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.image_factory import (
    EXIF_ORIENTATION_TAG,
    EXIF_ROTATE_90_CLOCKWISE,
    encode,
    text_image,
)
from tests.ocr_support import requires_tesseract, requires_text_shaping

pytestmark = requires_tesseract


@pytest.fixture
def engine() -> TesseractOcrEngine:
    return TesseractOcrEngine()


def test_every_supported_language_is_installed(engine: TesseractOcrEngine) -> None:
    engine.check_languages(list(OcrLanguage))


def test_reads_english(engine: TesseractOcrEngine) -> None:
    image = text_image(["Invoice number 2026", "Total amount paid"])

    text = engine.recognise(image, [OcrLanguage.ENGLISH])

    for keyword in ("Invoice", "2026", "Total", "paid"):
        assert keyword in text


def test_reads_french_accents(engine: TesseractOcrEngine) -> None:
    image = text_image(["Facture numéro été", "Montant réglé à Genève"])

    text = engine.recognise(image, [OcrLanguage.FRENCH])

    for keyword in ("numéro", "été", "réglé", "Genève"):
        assert keyword in text


@requires_text_shaping
def test_reads_arabic(engine: TesseractOcrEngine) -> None:
    image = text_image(["مرحبا بالعالم", "الفاتورة رقم مدفوعة"])

    text = engine.recognise(image, [OcrLanguage.ARABIC])

    for keyword in ("مرحبا", "الفاتورة", "مدفوعة"):
        assert keyword in text


def test_reads_a_mixed_language_page(engine: TesseractOcrEngine) -> None:
    image = text_image(["Facture réglée", "Invoice settled"])

    text = engine.recognise(image, [OcrLanguage.FRENCH, OcrLanguage.ENGLISH])

    for keyword in ("Facture", "réglée", "Invoice", "settled"):
        assert keyword in text


def test_blank_page_gives_empty_text(engine: TesseractOcrEngine) -> None:
    assert engine.recognise(Image.new("L", (600, 400), "white"), [OcrLanguage.ENGLISH]) == ""


def test_reads_a_sideways_phone_photo_once_loaded(engine: TesseractOcrEngine) -> None:
    # The camera stores the pixels sideways and the rotation in EXIF.
    sideways = text_image(["Receipt total"], mode="RGB").rotate(90, expand=True)
    exif = Image.Exif()
    exif[EXIF_ORIENTATION_TAG] = EXIF_ROTATE_90_CLOCKWISE
    photo = encode(sideways, "JPEG", exif=exif, quality=95)

    text = engine.recognise(load_image(photo), [OcrLanguage.ENGLISH])

    assert "Receipt" in text


def test_reads_black_text_on_a_transparent_png_once_loaded(engine: TesseractOcrEngine) -> None:
    page = text_image(["Transparent label"])
    # The text keeps its black pixels; the white page becomes fully transparent.
    transparent = Image.new("RGBA", page.size, (0, 0, 0, 0))
    transparent.putalpha(page.point(lambda value: 255 - value))

    text = engine.recognise(load_image(encode(transparent, "PNG")), [OcrLanguage.ENGLISH])

    assert "Transparent" in text
