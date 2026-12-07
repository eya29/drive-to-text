"""The OCR interface: what the extraction code needs from any OCR engine.

The router depends on this protocol, not on Tesseract, so tests use a fake engine and another
engine can be added without touching the router.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol

from PIL import Image


class OcrLanguage(StrEnum):
    """Languages the app recognises. Values are Tesseract's language pack names."""

    ENGLISH = "eng"
    FRENCH = "fra"
    ARABIC = "ara"


class OcrEngine(Protocol):
    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> str:
        """Return the text in the image, cleaned for display. Empty when it has none.

        `image` is in mode 1, L or RGB (see images.load_image). `languages` lists the
        languages the text may be in, most likely first; at least one is required.
        Raises an ExtractionError subclass when recognition fails.
        """
        ...
