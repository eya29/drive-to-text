"""Decide how to read a file, then read it: the PDF text layer, or OCR.

The decision comes from the file's content (its first bytes), never from its name or the
type Drive reports: a renamed file can't reach the wrong extractor.
"""

from collections.abc import Sequence

from app.services.extraction.errors import UnsupportedFileError
from app.services.extraction.images import MAX_IMAGE_PIXELS, load_image
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrEngine, OcrLanguage
from app.services.extraction.pdf import extract_text_layer
from app.services.extraction.sniff import FileKind, detect_file_kind

NO_TEXT_WARNING = (
    "No text was found in this file. If it does contain text, check that the scan is sharp "
    "and that the right OCR languages are selected."
)


class ExtractionRouter:
    """Reads a file's text with the right extractor for its content.

    Blocking and CPU-bound: call `extract` from a worker thread, not from the event loop.
    """

    def __init__(self, ocr: OcrEngine, *, max_image_pixels: int = MAX_IMAGE_PIXELS) -> None:
        self._ocr = ocr
        self._max_image_pixels = max_image_pixels

    def extract(self, content: bytes, languages: Sequence[OcrLanguage]) -> ExtractionResult:
        """Return the text of every page and how it was read.

        `languages` are used for OCR. Raises an ExtractionError subclass, with a message for
        the user, when the file can't be read. A file with no text is not an error: its
        result carries a warning instead.
        """
        if not languages:
            raise ValueError("at least one OCR language is required")
        kind = detect_file_kind(content)
        match kind:
            case FileKind.PDF:
                pages = self._read_pdf(content)
            case FileKind.PNG | FileKind.JPEG:
                pages = self._read_image(content, languages)
            case None:
                raise UnsupportedFileError()
        warnings = () if any(page.text for page in pages) else (NO_TEXT_WARNING,)
        return ExtractionResult(kind=kind, pages=tuple(pages), warnings=warnings)

    def _read_pdf(self, content: bytes) -> list[PageText]:
        return [
            PageText(index=page.index, method=ExtractionMethod.PDF_PARSER, text=page.text)
            for page in extract_text_layer(content)
        ]

    def _read_image(self, content: bytes, languages: Sequence[OcrLanguage]) -> list[PageText]:
        image = load_image(content, max_pixels=self._max_image_pixels)
        text = self._ocr.recognise(image, languages)
        return [PageText(index=0, method=ExtractionMethod.OCR, text=text)]
