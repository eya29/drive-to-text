"""Catch OCR text read with the wrong languages, read it again with all of them, and say so.

Tesseract reads any image with the languages it is given: Arabic read as French comes back
as Latin letters that mean nothing, with no error. Its word confidence gives it away. On
clean pages, text read with the right languages scores about 95, and with the wrong ones
about 40. A page that scores low is read again with every language, and the second reading
is kept only when it is clearly better.
"""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image

from app.services.extraction.ocr import OcrEngine, OcrLanguage, RecognisedText

# Below this mean word confidence, the selected languages may not be the page's.
DOUBTFUL_CONFIDENCE = 80.0
# A second reading must beat the first by this much: on a blurry page in the right language,
# adding languages changes the score by a few points only.
MIN_CONFIDENCE_GAIN = 10.0
# Below this, even the best reading probably holds many wrong words.
LOW_CONFIDENCE = 60.0
# Share of a text's letters a script must have to count as found: a few stray letters read
# from a stamp or a logo don't make a page Arabic.
MIN_SCRIPT_SHARE = 0.2


class Script(StrEnum):
    """Writing systems the app reads, named as Unicode names their letters."""

    ARABIC = "ARABIC"
    LATIN = "LATIN"


SCRIPT_LANGUAGES = {
    Script.ARABIC: frozenset({OcrLanguage.ARABIC}),
    Script.LATIN: frozenset({OcrLanguage.ENGLISH, OcrLanguage.FRENCH}),
}
SCRIPT_DESCRIPTIONS = {Script.ARABIC: "Arabic", Script.LATIN: "English or French"}


@dataclass(frozen=True)
class CheckedText:
    """The text of one image, and what the user should know about how it was read."""

    text: str
    # The selected languages didn't fit, and every language gave a clearly better reading.
    read_with_all_languages: bool = False
    low_confidence: bool = False


def recognise_checked(
    ocr: OcrEngine, image: Image.Image, languages: Sequence[OcrLanguage]
) -> CheckedText:
    """Read the image, and again with every language when the first reading looks wrong.

    Costs a second OCR run only for pages that score low.
    """
    first = ocr.recognise(image, languages)
    others = [language for language in OcrLanguage if language not in languages]
    if not others or not _is_doubtful(first):
        return _checked(first)
    # The selected languages stay first: Tesseract favours the first language it is given.
    second = ocr.recognise(image, [*languages, *others])
    if _score(second) - _score(first) >= MIN_CONFIDENCE_GAIN:
        return _checked(second, read_with_all_languages=True)
    return _checked(first)


def ocr_warnings(
    pages: Sequence[tuple[int, CheckedText]],
    languages: Sequence[OcrLanguage],
    *,
    paged: bool,
) -> list[str]:
    """The warnings for the OCR pages of one file, given as (0-based index, checked text).

    `paged` is False for an image, whose warnings don't name pages.
    """
    warnings: list[str] = []
    reread = [(index, page) for index, page in pages if page.read_with_all_languages]
    unselected = _unselected_scripts([page.text for _, page in reread], languages)
    # A page in a selected script can still read a little better with every language (Arabic
    # with Latin digits, say). The better text is kept, but there is nothing to tell the user.
    if unselected:
        where = _where([index for index, _ in reread], paged)
        warnings.append(_language_warning(unselected, where))
    doubtful = [index for index, page in pages if page.low_confidence]
    if doubtful:
        warnings.append(
            f"{_where(doubtful, paged, capitalise=True)} read with low confidence and may "
            "contain wrong words. Check that the scan is sharp and that the right OCR "
            "languages are selected."
        )
    return warnings


def scripts_in(text: str) -> set[Script]:
    """The scripts that make up at least MIN_SCRIPT_SHARE of the text's letters."""
    counts = dict.fromkeys(Script, 0)
    letters = 0
    for char in text:
        if not char.isalpha():
            continue
        letters += 1
        script = _script_of(char)
        if script is not None:
            counts[script] += 1
    if not letters:
        return set()
    return {script for script, count in counts.items() if count / letters >= MIN_SCRIPT_SHARE}


def _is_doubtful(result: RecognisedText) -> bool:
    # No word read: a blank page, not a wrong language. The no-text warning covers it.
    return result.confidence is not None and result.confidence < DOUBTFUL_CONFIDENCE


def _score(result: RecognisedText) -> float:
    return result.confidence if result.confidence is not None else 0.0


def _checked(result: RecognisedText, *, read_with_all_languages: bool = False) -> CheckedText:
    return CheckedText(
        text=result.text,
        read_with_all_languages=read_with_all_languages,
        low_confidence=result.confidence is not None and result.confidence < LOW_CONFIDENCE,
    )


def _script_of(char: str) -> Script | None:
    name = unicodedata.name(char, "")
    return next((script for script in Script if name.startswith(script.value)), None)


def _unselected_scripts(texts: Sequence[str], languages: Sequence[OcrLanguage]) -> list[Script]:
    found = set().union(*(scripts_in(text) for text in texts))
    return [
        script
        for script in Script
        if script in found and not SCRIPT_LANGUAGES[script] & set(languages)
    ]


def _language_warning(scripts: Sequence[Script], where: str) -> str:
    found = " and ".join(SCRIPT_DESCRIPTIONS[script] for script in scripts)
    return (
        f"The text looks like {found}, which is not among the selected OCR languages, so "
        f"{where} read again with all languages. Select {found} to read it in one pass."
    )


def _where(indexes: Sequence[int], paged: bool, *, capitalise: bool = False) -> str:
    """'the text was', 'page 2 was' or 'pages 2, 5 were', for a warning's sentence."""
    if not paged:
        subject, verb = "the text", "was"
    elif len(indexes) == 1:
        subject, verb = f"page {indexes[0] + 1}", "was"
    else:
        subject, verb = f"pages {', '.join(str(index + 1) for index in indexes)}", "were"
    phrase = f"{subject} {verb}"
    return phrase[0].upper() + phrase[1:] if capitalise else phrase
