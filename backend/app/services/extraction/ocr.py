"""The OCR interface: what the extraction code needs from any OCR engine.

The router depends on this protocol, not on Tesseract, so tests use a fake engine and another
engine can be added without touching the router.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from PIL import Image


class OcrLanguage(StrEnum):
    """Languages the app recognises. Values are Tesseract's language pack names."""

    ENGLISH = "eng"
    FRENCH = "fra"
    ARABIC = "ara"


@dataclass(frozen=True)
class RecognisedText:
    """Text read by OCR, and how sure the engine is of it."""

    text: str  # cleaned for display; empty when the image has no text
    # Mean confidence of the words read, from 0 to 100. None when no word was read.
    confidence: float | None = None


class OcrEngine(Protocol):
    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> RecognisedText:
        """Return the text in the image and the engine's confidence in it.

        `image` is in mode 1, L or RGB (see images.load_image). `languages` lists the
        languages the text may be in, most likely first; at least one is required.
        Raises an ExtractionError subclass when recognition fails.
        """
        ...
