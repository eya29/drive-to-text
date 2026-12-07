"""Read PDFs with pypdfium2 (PDFium, BSD-3-Clause / Apache-2.0).

Extracts the text layer of native PDFs, and renders pages without one to images for OCR.
"""

import math
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

from app.services.extraction.errors import CorruptPdfError, EncryptedPdfError
from app.services.extraction.text import normalise_text

# PDFium is not thread-safe. Files are processed in worker threads, so every call into
# PDFium, in this module and any other, must hold this lock.
PDFIUM_LOCK = threading.Lock()

# Opening fails with one of these when the file is protected rather than damaged: a missing
# password, or a security handler PDFium doesn't support (certificate encryption, for example).
PROTECTED_PDF_ERROR_CODES = frozenset({pdfium_c.FPDF_ERR_PASSWORD, pdfium_c.FPDF_ERR_SECURITY})

# PDF page sizes are in points: 72 per inch.
POINTS_PER_INCH = 72

Bounds = tuple[float, float, float, float]  # left, bottom, right, top, in points
# Scans are sometimes drawn inside forms (reusable blocks of content), which can be nested.
# Same depth limit as pypdfium2's own default.
MAX_FORM_DEPTH = 15


@dataclass(frozen=True)
class PdfPageText:
    index: int  # 0-based page number
    text: str  # Empty when the page has no text layer (a scanned page, a blank page).
    # Share of the page covered by images, from 0 to 1 (a scanned page is close to 1).
    # None when it wasn't measured.
    image_coverage: float | None = None


# Called with a page's text: True when that page's image coverage is needed.
CoverageFilter = Callable[[str], bool]


def _every_page(_text: str) -> bool:
    return True


def extract_text_layer(
    content: bytes, *, measure_coverage: CoverageFilter = _every_page
) -> list[PdfPageText]:
    """Return the text layer of every page, in page order, with how much of it is image.

    Image coverage is measured only on pages for which `measure_coverage` returns True:
    it walks every object on the page, which is slow on drawings made of many shapes.
    Raises EncryptedPdfError or CorruptPdfError when the PDF can't be read.
    PDFs protected only by an owner password (print or copy restrictions) open normally.
    """
    with PDFIUM_LOCK:
        document = open_pdf(content)
        try:
            return [_read_page(document, index, measure_coverage) for index in range(len(document))]
        finally:
            document.close()


def render_page(content: bytes, index: int, *, dpi: int, max_pixels: int) -> Image.Image:
    """Render one page as a grayscale image for OCR.

    Renders at `dpi`, or lower for a page so large that the image would exceed `max_pixels`
    (a poster-size page at 300 dpi takes hundreds of megabytes). The document is opened for
    this page only, so PDFIUM_LOCK is held while one page renders, never during OCR.
    Raises EncryptedPdfError or CorruptPdfError when the page can't be rendered.
    """
    with PDFIUM_LOCK:
        document = open_pdf(content)
        try:
            page = document[index]
            try:
                width, height = page.get_size()
                scale = _render_scale(width, height, dpi=dpi, max_pixels=max_pixels)
                # Grayscale: a third of the memory of colour, and Tesseract binarises anyway.
                bitmap = page.render(scale=scale, grayscale=True)
                try:
                    # The image keeps the bitmap's buffer, which pypdfium2 allocates in Python,
                    # so closing the bitmap here doesn't free the pixels.
                    image: Image.Image = bitmap.to_pil()
                    return image
                finally:
                    bitmap.close()
            finally:
                page.close()
        except pdfium.PdfiumError as error:
            raise CorruptPdfError() from error
        finally:
            document.close()


def _render_scale(width: float, height: float, *, dpi: int, max_pixels: int) -> float:
    """Pixels per point: `dpi`, unless the rendered image would exceed `max_pixels`."""
    width, height = max(width, 1), max(height, 1)
    # pypdfium2 rounds each side up, so the largest scale s keeps
    # (width*s + 1) * (height*s + 1) <= max_pixels: the positive root of that quadratic.
    area, sides = width * height, width + height
    largest_scale = (math.sqrt(sides**2 + 4 * area * (max_pixels - 1)) - sides) / (2 * area)
    return min(dpi / POINTS_PER_INCH, largest_scale)


def open_pdf(content: bytes) -> pdfium.PdfDocument:
    """Open a PDF, turning PDFium failures into user-facing errors. Caller holds PDFIUM_LOCK."""
    # PDFium also refuses PDFs with zero pages, so they are reported as damaged too.
    try:
        return pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        if error.err_code in PROTECTED_PDF_ERROR_CODES:
            raise EncryptedPdfError() from error
        raise CorruptPdfError() from error


def _read_page(
    document: pdfium.PdfDocument, index: int, measure_coverage: CoverageFilter
) -> PdfPageText:
    # A document can open while one of its pages is broken (missing page object,
    # unreadable content): that is a damaged PDF too, not an internal error.
    try:
        page = document[index]
        try:
            text_page = page.get_textpage()
            try:
                # get_text_range returns every character of the text layer. get_text_bounded
                # would drop text placed outside the page box, and a page left with no text
                # would then be mistaken for a scan.
                text = normalise_text(text_page.get_text_range())
            finally:
                text_page.close()
            image_coverage = _image_coverage(page) if measure_coverage(text) else None
        finally:
            page.close()
    except pdfium.PdfiumError as error:
        raise CorruptPdfError() from error
    return PdfPageText(index=index, text=text, image_coverage=image_coverage)


def _image_coverage(page: pdfium.PdfPage) -> float:
    """Share of the visible page covered by images, from 0 to 1.

    Images are summed, as some scanners store a page as several strips. Overlaps count twice,
    so the result is capped at 1.
    """
    page_bounds: Bounds = page.get_bbox()
    left, bottom, right, top = page_bounds
    page_area = (right - left) * (top - bottom)
    if page_area <= 0:
        return 0.0
    covered = 0.0
    for image_left, image_bottom, image_right, image_top in _image_bounds(page):
        # Only the part of the image inside the visible page counts.
        width = min(right, image_right) - max(left, image_left)
        height = min(top, image_top) - max(bottom, image_bottom)
        if width > 0 and height > 0:
            covered += width * height
    return min(covered / page_area, 1.0)


def _image_bounds(
    page: pdfium.PdfPage,
    form: pdfium.PdfObject | None = None,
    to_page: pdfium.PdfMatrix | None = None,
    depth: int = 0,
) -> Iterator[Bounds]:
    """Bounds of every image on the page, in page coordinates, including images in forms.

    PDFium gives the bounds of an object inside a form in the form's own coordinates, so they
    are mapped to the page through the matrices of the forms around it.
    """
    to_page = to_page or pdfium.PdfMatrix()  # identity on the page itself
    # max_depth=1: list this level only; forms are walked here to track their matrices.
    for page_object in page.get_objects(max_depth=1, form=form):
        if page_object.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
            bounds: Bounds = to_page.on_rect(*page_object.get_bounds())
            yield bounds
        elif page_object.type == pdfium_c.FPDF_PAGEOBJ_FORM and depth < MAX_FORM_DEPTH:
            form_to_page = page_object.get_matrix().multiply(to_page)
            yield from _image_bounds(page, page_object, form_to_page, depth + 1)
