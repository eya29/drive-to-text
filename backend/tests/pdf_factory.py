"""Build small, valid PDFs in tests, so no binary fixtures are committed.

Each page is one of:
- a string: text drawn in Helvetica (WinAnsi encoding: Latin letters and accents);
- an image: drawn over the whole page with no text layer, like a scanned page;
- an ImagePage: an image in chosen boxes, with an optional line of real text on top;
- None: no content at all, like a blank page.
"""

import zlib
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image

PDF_HEADER = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
CATALOG_ID, PAGES_ID, FONT_ID = 1, 2, 3
LETTER_SIZE = (612, 792)  # points, 72 per inch

Box = tuple[int, int, int, int]  # x, y, width, height in points


@dataclass(frozen=True)
class ImagePage:
    """An image on the page, with an optional line of text such as a scanner's watermark."""

    image: Image.Image
    boxes: tuple[Box, ...] = ()  # where the image is drawn, once per box; empty: the whole page
    text: str | None = None  # drawn as real text at the bottom of the page
    # Wraps the image in this many nested forms (reusable blocks of content), each drawn in a
    # unit square: the page scales the outermost one, as some PDF tools do with scans.
    form_depth: int = 0


PdfPage = str | Image.Image | ImagePage | None


def make_pdf(pages: Sequence[PdfPage], page_size: tuple[int, int] = LETTER_SIZE) -> bytes:
    objects: dict[int, bytes] = {
        CATALOG_ID: b"<< /Type /Catalog /Pages 2 0 R >>",
        FONT_ID: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    }
    width, height = page_size
    page_ids: list[int] = []
    next_id = FONT_ID + 1
    for page in pages:
        page_id, content_id = next_id, next_id + 1
        next_id += 2
        resources = b"/Font << /F1 3 0 R >>"
        if isinstance(page, Image.Image):
            page = ImagePage(page)
        if isinstance(page, ImagePage):
            drawn_id = next_id
            next_id += 1
            objects[drawn_id] = _image_xobject(page.image)
            for _ in range(page.form_depth):
                inner_id, drawn_id = drawn_id, next_id
                next_id += 1
                objects[drawn_id] = _unit_square_form(inner_id)
            resources += b" /XObject << /Im1 %d 0 R >>" % drawn_id
            stream = _image_stream(page, page_size)
        else:
            stream = _text_stream(page)
        objects[content_id] = _stream_object(b"", stream)
        objects[page_id] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
            b"/Resources << %s >> /Contents %d 0 R >>" % (width, height, resources, content_id)
        )
        page_ids.append(page_id)
    kids = b" ".join(b"%d 0 R" % page_id for page_id in page_ids)
    objects[PAGES_ID] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids))

    pdf = bytearray(PDF_HEADER)
    offsets: dict[int, int] = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(pdf)
        pdf += b"%d 0 obj\n%s\nendobj\n" % (object_id, objects[object_id])

    xref_offset = len(pdf)
    size = max(objects) + 1
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for object_id in range(1, size):
        pdf += b"%010d 00000 n \n" % offsets[object_id]
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref_offset)
    return bytes(pdf)


def _stream_object(dictionary: bytes, data: bytes) -> bytes:
    return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (dictionary, len(data), data)


def _image_xobject(image: Image.Image) -> bytes:
    grayscale = image.convert("L")
    dictionary = b"/Type /XObject /Subtype /Image /Width %d /Height %d " % grayscale.size
    dictionary += b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"
    return _stream_object(dictionary, zlib.compress(grayscale.tobytes()))


def _unit_square_form(inner_id: int) -> bytes:
    """A form that draws the object `inner_id` (an image or another form) in a unit square."""
    dictionary = b"/Type /XObject /Subtype /Form /BBox [0 0 1 1] "
    dictionary += b"/Resources << /XObject << /Im1 %d 0 R >> >>" % inner_id
    return _stream_object(dictionary, b"/Im1 Do")


def _image_stream(page: ImagePage, page_size: tuple[int, int]) -> bytes:
    boxes = page.boxes or ((0, 0, *page_size),)
    stream = b" ".join(
        b"q %d 0 0 %d %d %d cm /Im1 Do Q" % (width, height, x, y) for x, y, width, height in boxes
    )
    if page.text:
        stream += b" BT /F1 8 Tf 72 20 Td (%s) Tj ET" % _escape(page.text)
    return stream


def _text_stream(text: str | None) -> bytes:
    if not text:
        return b""
    lines = b" T* ".join(b"(%s) Tj" % _escape(line) for line in text.split("\n"))
    return b"BT /F1 12 Tf 14 TL 72 720 Td " + lines + b" ET"


def _escape(line: str) -> bytes:
    encoded = line.encode("cp1252")
    return encoded.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
