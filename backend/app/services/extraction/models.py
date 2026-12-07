"""What text extraction returns for one file: the text of each page and how it was read."""

from dataclasses import dataclass
from enum import StrEnum

from app.services.extraction.sniff import FileKind

# Pages are separated by a blank line in the file's full text.
PAGE_SEPARATOR = "\n\n"


class ExtractionMethod(StrEnum):
    PDF_PARSER = "pdf_parser"  # the PDF's own text layer
    OCR = "ocr"  # text recognised in an image or a rendered page
    PDF_PARSER_AND_OCR = "pdf_parser+ocr"  # a PDF with both kinds of pages


@dataclass(frozen=True)
class PageText:
    index: int  # 0-based page number; an image is page 0
    method: ExtractionMethod  # PDF_PARSER or OCR
    text: str


@dataclass(frozen=True)
class ExtractionResult:
    kind: FileKind
    pages: tuple[PageText, ...]  # in page order, never empty
    warnings: tuple[str, ...] = ()  # for the user: the text may be incomplete

    @property
    def method(self) -> ExtractionMethod:
        methods = {page.method for page in self.pages}
        if len(methods) > 1:
            return ExtractionMethod.PDF_PARSER_AND_OCR
        return methods.pop()

    @property
    def text(self) -> str:
        return PAGE_SEPARATOR.join(page.text for page in self.pages if page.text)
