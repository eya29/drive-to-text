"""Text read with the wrong OCR languages: caught, read again with all of them, and reported.

The end-to-end tests run the real Tesseract. The rules on when to read again and which
reading to keep are tested with a scripted engine, as a real page can't be made to score
exactly 79 or 81.
"""

from collections.abc import Sequence

import pytest
from PIL import Image

from app.services.extraction.language_check import (
    CheckedText,
    Script,
    ocr_warnings,
    recognise_checked,
    scripts_in,
)
from app.services.extraction.ocr import OcrLanguage, RecognisedText
from app.services.extraction.router import ExtractionRouter
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.image_factory import encode, text_image
from tests.ocr_support import requires_tesseract, requires_text_shaping

ENGLISH, FRENCH, ARABIC = OcrLanguage.ENGLISH, OcrLanguage.FRENCH, OcrLanguage.ARABIC
ARABIC_LINES = ["مرحبا بكم في هذا الاختبار", "الفاتورة رقم مدفوعة"]
ENGLISH_LINES = ["Invoice number 2026", "Total amount paid"]


class ScriptedOcr:
    """Answers each call with the next scripted result, and records the languages asked."""

    def __init__(self, *results: RecognisedText) -> None:
        self._results = list(results)
        self.calls: list[list[OcrLanguage]] = []

    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> RecognisedText:
        self.calls.append(list(languages))
        return self._results.pop(0)


def _blank() -> Image.Image:
    return Image.new("L", (10, 10), "white")


# --- end to end, with the real Tesseract --------------------------------------------


@requires_tesseract
@requires_text_shaping
def test_arabic_image_read_as_french_and_english_is_read_again_and_named() -> None:
    router = ExtractionRouter(TesseractOcrEngine())

    result = router.extract(encode(text_image(ARABIC_LINES), "PNG"), [FRENCH, ENGLISH])

    for keyword in ("مرحبا", "الفاتورة", "مدفوعة"):
        assert keyword in result.text
    assert result.warnings == (
        "The text looks like Arabic, which is not among the selected OCR languages, so the "
        "text was read again with all languages. Select Arabic to read it in one pass.",
    )


@requires_tesseract
def test_english_image_read_as_arabic_is_read_again_and_named() -> None:
    router = ExtractionRouter(TesseractOcrEngine())

    result = router.extract(encode(text_image(ENGLISH_LINES), "PNG"), [ARABIC])

    assert "Invoice" in result.text
    assert len(result.warnings) == 1
    assert "looks like English or French" in result.warnings[0]


@requires_tesseract
def test_image_in_a_selected_language_is_read_once_without_warning() -> None:
    router = ExtractionRouter(TesseractOcrEngine())

    result = router.extract(encode(text_image(ENGLISH_LINES), "PNG"), [ENGLISH])

    assert "Invoice" in result.text
    assert result.warnings == ()


# --- when to read again, and which reading to keep -----------------------------------


def test_a_confident_reading_is_kept_without_a_second_one() -> None:
    ocr = ScriptedOcr(RecognisedText("good", 81.0))

    assert recognise_checked(ocr, _blank(), [ENGLISH]) == CheckedText("good")
    assert ocr.calls == [[ENGLISH]]


def test_a_doubtful_reading_is_read_again_with_the_selected_languages_first() -> None:
    ocr = ScriptedOcr(RecognisedText("bad", 40.0), RecognisedText("good", 95.0))

    checked = recognise_checked(ocr, _blank(), [FRENCH])

    assert checked == CheckedText("good", read_with_all_languages=True)
    assert ocr.calls == [[FRENCH], [FRENCH, ENGLISH, ARABIC]]


@pytest.mark.parametrize(
    ("second_confidence", "kept"), [(79.9, "first"), (80.0, "second")], ids=["small", "enough"]
)
def test_the_second_reading_is_kept_only_when_clearly_better(
    second_confidence: float, kept: str
) -> None:
    ocr = ScriptedOcr(RecognisedText("first", 70.0), RecognisedText("second", second_confidence))

    assert recognise_checked(ocr, _blank(), [ENGLISH]).text == kept


def test_nothing_is_read_again_when_every_language_is_selected() -> None:
    ocr = ScriptedOcr(RecognisedText("poor", 30.0))

    checked = recognise_checked(ocr, _blank(), [ARABIC, FRENCH, ENGLISH])

    assert checked == CheckedText("poor", low_confidence=True)
    assert len(ocr.calls) == 1


def test_a_page_without_words_is_not_read_again() -> None:
    ocr = ScriptedOcr(RecognisedText(""))

    assert recognise_checked(ocr, _blank(), [ENGLISH]) == CheckedText("")


# --- warnings -----------------------------------------------------------------------


def test_pdf_warnings_name_the_pages() -> None:
    pages = [
        (0, CheckedText("Bonjour")),
        (2, CheckedText("مرحبا بكم", read_with_all_languages=True)),
        (4, CheckedText("مرحبا", read_with_all_languages=True, low_confidence=True)),
    ]

    warnings = ocr_warnings(pages, [ENGLISH], paged=True)

    assert warnings == [
        "The text looks like Arabic, which is not among the selected OCR languages, so pages "
        "3, 5 were read again with all languages. Select Arabic to read it in one pass.",
        "Page 5 was read with low confidence and may contain wrong words. Check that the scan "
        "is sharp and that the right OCR languages are selected.",
    ]


def test_a_better_reading_in_a_selected_script_keeps_quiet() -> None:
    # Arabic selected and found: the second reading was only a little better (its digits),
    # so there is nothing for the user to change.
    pages = [(0, CheckedText("فاتورة رقم 12", read_with_all_languages=True))]

    assert ocr_warnings(pages, [ARABIC], paged=False) == []


@pytest.mark.parametrize(
    ("text", "scripts"),
    [
        ("Invoice 2026", {Script.LATIN}),
        ("مرحبا بكم", {Script.ARABIC}),
        ("Facture فاتورة", {Script.LATIN, Script.ARABIC}),
        ("A long English sentence with one ع", {Script.LATIN}),
        ("12 345 --", set()),
    ],
    ids=["latin", "arabic", "both", "stray-letter", "no-letters"],
)
def test_scripts_in_counts_only_scripts_with_a_real_share(text: str, scripts: set[Script]) -> None:
    assert scripts_in(text) == scripts
