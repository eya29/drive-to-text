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


def test_reads_english(engine: TesseractOcrEngine) -> None:
    image = text_image(["Invoice number 2026", "Total amount paid"])

    text = engine.recognise(image, [OcrLanguage.ENGLISH]).text

    for keyword in ("Invoice", "2026", "Total", "paid"):
        assert keyword in text


def test_reads_french_accents(engine: TesseractOcrEngine) -> None:
    image = text_image(["Facture numéro été", "Montant réglé à Genève"])

    text = engine.recognise(image, [OcrLanguage.FRENCH]).text

    for keyword in ("numéro", "été", "réglé", "Genève"):
        assert keyword in text


@requires_text_shaping
def test_reads_arabic(engine: TesseractOcrEngine) -> None:
    image = text_image(["مرحبا بالعالم", "الفاتورة رقم مدفوعة"])

    text = engine.recognise(image, [OcrLanguage.ARABIC]).text

    for keyword in ("مرحبا", "الفاتورة", "مدفوعة"):
        assert keyword in text


def test_reads_a_mixed_language_page(engine: TesseractOcrEngine) -> None:
    image = text_image(["Facture réglée", "Invoice settled"])

    text = engine.recognise(image, [OcrLanguage.FRENCH, OcrLanguage.ENGLISH]).text

    for keyword in ("Facture", "réglée", "Invoice", "settled"):
        assert keyword in text


def test_blank_page_gives_empty_text(engine: TesseractOcrEngine) -> None:
    assert engine.recognise(Image.new("L", (600, 400), "white"), [OcrLanguage.ENGLISH]).text == ""


def test_reads_a_sideways_phone_photo_once_loaded(engine: TesseractOcrEngine) -> None:
    # The camera stores the pixels sideways and the rotation in EXIF.
    sideways = text_image(["Receipt total"], mode="RGB").rotate(90, expand=True)
    exif = Image.Exif()
    exif[EXIF_ORIENTATION_TAG] = EXIF_ROTATE_90_CLOCKWISE
    photo = encode(sideways, "JPEG", exif=exif, quality=95)

    text = engine.recognise(load_image(photo), [OcrLanguage.ENGLISH]).text

    assert "Receipt" in text


def test_reads_black_text_on_a_transparent_png_once_loaded(engine: TesseractOcrEngine) -> None:
    page = text_image(["Transparent label"])
    # The text keeps its black pixels; the white page becomes fully transparent.
    transparent = Image.new("RGBA", page.size, (0, 0, 0, 0))
    transparent.putalpha(page.point(lambda value: 255 - value))

    text = engine.recognise(load_image(encode(transparent, "PNG")), [OcrLanguage.ENGLISH]).text

    assert "Transparent" in text


# --- confidence, and the text rebuilt from the word table ---------------------------


def test_text_in_the_selected_language_is_read_with_high_confidence(
    engine: TesseractOcrEngine,
) -> None:
    image = text_image(["Invoice number 2026", "Total amount paid"])

    result = engine.recognise(image, [OcrLanguage.ENGLISH])

    assert result.confidence is not None
    assert result.confidence > 85


@requires_text_shaping
def test_arabic_read_as_french_and_english_has_low_confidence(engine: TesseractOcrEngine) -> None:
    image = text_image(["مرحبا بكم في هذا الاختبار", "النص مكتوب باللغة العربية"])

    result = engine.recognise(image, [OcrLanguage.FRENCH, OcrLanguage.ENGLISH])

    assert result.confidence is not None
    assert result.confidence < 60


def test_blank_page_has_no_confidence(engine: TesseractOcrEngine) -> None:
    result = engine.recognise(Image.new("L", (600, 400), "white"), [OcrLanguage.ENGLISH])

    assert result.confidence is None


def test_lines_and_blocks_keep_their_breaks(engine: TesseractOcrEngine) -> None:
    page = Image.new("L", (1400, 900), "white")
    page.paste(text_image(["First block line one", "First block line two"]), (60, 60))
    page.paste(text_image(["Second block far below"]), (60, 600))

    text = engine.recognise(page, [OcrLanguage.ENGLISH]).text

    assert text == ("First block line one\nFirst block line two\n\nSecond block far below")
