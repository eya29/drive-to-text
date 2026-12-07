"""Build small, valid PDFs in tests, so no binary fixtures are committed.

Each page gets its text drawn in Helvetica (WinAnsi encoding: Latin letters and accents).
A page given as None has no content at all, like a scanned page without a text layer.
"""

from collections.abc import Sequence

PDF_HEADER = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
CATALOG_ID, PAGES_ID, FONT_ID = 1, 2, 3


def make_pdf(page_texts: Sequence[str | None]) -> bytes:
    objects: dict[int, bytes] = {
        CATALOG_ID: b"<< /Type /Catalog /Pages 2 0 R >>",
        FONT_ID: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    }
    page_ids: list[int] = []
    next_id = FONT_ID + 1
    for text in page_texts:
        page_id, content_id = next_id, next_id + 1
        next_id += 2
        stream = _content_stream(text)
        objects[content_id] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        objects[page_id] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % content_id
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


def _content_stream(text: str | None) -> bytes:
    if not text:
        return b""
    lines = b" T* ".join(b"(%s) Tj" % _escape(line) for line in text.split("\n"))
    return b"BT /F1 12 Tf 14 TL 72 720 Td " + lines + b" ET"


def _escape(line: str) -> bytes:
    encoded = line.encode("cp1252")
    return encoded.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
