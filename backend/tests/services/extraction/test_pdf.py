from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfWriter

from app.services.extraction.errors import CorruptPdfError, EncryptedPdfError
from app.services.extraction.pdf import PdfPageText, extract_text_layer, render_page
from tests.pdf_factory import ImagePage, PdfPage, make_pdf

BLACK, WHITE = 0, 255


def test_reads_text_of_a_single_page() -> None:
    pages = extract_text_layer(make_pdf(["Invoice 2026-001"]))

    assert pages == [PdfPageText(index=0, text="Invoice 2026-001", image_coverage=0.0)]


def test_keeps_page_order_and_numbers() -> None:
    pages = extract_text_layer(make_pdf(["First page", "Second page", "Third page"]))

    assert [(page.index, page.text) for page in pages] == [
        (0, "First page"),
        (1, "Second page"),
        (2, "Third page"),
    ]


def test_keeps_text_placed_outside_the_page_box() -> None:
    # The text starts above the 792-point page height, outside the visible area.
    pdf = make_pdf(["Outside the box"])
    moved = pdf.replace(b"72 720 Td", b"72 900 Td")
    assert moved != pdf

    pages = extract_text_layer(moved)

    assert pages[0].text == "Outside the box"


def test_page_without_text_layer_gives_empty_text() -> None:
    pages = extract_text_layer(make_pdf(["Typed page", None]))

    assert pages[1] == PdfPageText(index=1, text="", image_coverage=0.0)


def test_keeps_line_breaks_and_accents() -> None:
    pages = extract_text_layer(make_pdf(["Facture n° 42\nCafé crème (x2) — 7,50 €"]))

    assert pages[0].text == "Facture n° 42\nCafé crème (x2) — 7,50 €"


def test_parallel_calls_are_safe() -> None:
    # PDFium is not thread-safe: without the module lock this can crash the process.
    documents = {f"Document {number}": make_pdf([f"Document {number}"]) for number in range(8)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(extract_text_layer, list(documents.values()) * 10))

    assert [pages[0].text for pages in results] == list(documents) * 10


def test_keeps_hyphens_at_line_ends() -> None:
    pages = extract_text_layer(make_pdf(["A docu-\nment and a well-known\nhyphen-\nated word"]))

    assert pages[0].text == "A docu-\nment and a well-known\nhyphen-\nated word"


# --- unreadable PDFs ----------------------------------------------------------


def _encrypt(pdf: bytes, *, user_password: str, owner_password: str) -> bytes:
    writer = PdfWriter(clone_from=BytesIO(pdf))
    writer.encrypt(user_password=user_password, owner_password=owner_password, algorithm="RC4-128")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_password_protected_pdf_is_reported() -> None:
    locked = _encrypt(make_pdf(["Secret"]), user_password="open-me", owner_password="owner")

    with pytest.raises(EncryptedPdfError, match="password-protected"):
        extract_text_layer(locked)


def test_unsupported_encryption_is_reported_as_protected_not_damaged() -> None:
    # Certificate or custom security handlers: PDFium can't open them, but they aren't damaged.
    encrypted = _encrypt(make_pdf(["Secret"]), user_password="", owner_password="owner")
    custom_handler = encrypted.replace(b"/Filter /Standard", b"/Filter /Custom__")
    assert custom_handler != encrypted

    with pytest.raises(EncryptedPdfError, match="encrypted"):
        extract_text_layer(custom_handler)


def test_owner_password_only_pdf_is_still_read() -> None:
    # Restrictions such as "no copy" use an owner password; anyone can still open the file.
    restricted = _encrypt(make_pdf(["Readable"]), user_password="", owner_password="owner")

    assert extract_text_layer(restricted)[0].text == "Readable"


@pytest.mark.parametrize(
    "content",
    [
        b"%PDF-1.7\nthis is not a real pdf",
        make_pdf(["Cut short"])[:120],
        b"",
    ],
)
def test_damaged_pdf_is_reported(content: bytes) -> None:
    with pytest.raises(CorruptPdfError, match="damaged"):
        extract_text_layer(content)


def test_pdf_with_a_missing_page_object_is_reported_as_damaged() -> None:
    # The document opens, but its second page points to an object that does not exist.
    pdf = make_pdf(["Page one", "Page two"])
    broken = pdf.replace(b"/Kids [4 0 R 6 0 R]", b"/Kids [4 0 R 99 0 R]")
    assert broken != pdf

    with pytest.raises(CorruptPdfError, match="damaged"):
        extract_text_layer(broken)


def test_pdf_without_pages_is_reported_as_damaged() -> None:
    # PDFium refuses to load a document with zero pages.
    with pytest.raises(CorruptPdfError):
        extract_text_layer(make_pdf([]))


# --- rendering pages for OCR ----------------------------------------------------

OCR_DPI = 300
NO_PIXEL_LIMIT = 10**9


def test_renders_a_page_in_grayscale_at_the_requested_dpi() -> None:
    image = render_page(make_pdf(["Hello"]), 0, dpi=OCR_DPI, max_pixels=NO_PIXEL_LIMIT)

    # US Letter is 8.5 x 11 inches. pypdfium2 rounds each side up, so allow one pixel more.
    width, height = image.size
    assert image.mode == "L"
    assert (width - 2550, height - 3300) in {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_renders_the_requested_page() -> None:
    black_scan = Image.new("L", (40, 40), "black")
    pdf = make_pdf(["Text page", black_scan])

    text_page = render_page(pdf, 0, dpi=72, max_pixels=NO_PIXEL_LIMIT)
    scanned_page = render_page(pdf, 1, dpi=72, max_pixels=NO_PIXEL_LIMIT)

    assert text_page.getextrema()[1] == WHITE  # mostly white paper
    assert scanned_page.getextrema() == (BLACK, BLACK)  # the scan covers the whole page


def test_lowers_the_dpi_of_a_page_too_large_for_the_pixel_limit() -> None:
    poster = make_pdf([None], page_size=(3370, 4768))  # A0, 47 x 66 inches

    image = render_page(poster, 0, dpi=OCR_DPI, max_pixels=1_000_000)

    width, height = image.size
    assert width * height <= 1_000_000
    assert width * height > 990_000  # as sharp as the limit allows
    assert abs(width / height - 3370 / 4768) < 0.01  # proportions kept


def test_rendering_a_protected_pdf_is_reported() -> None:
    locked = _encrypt(make_pdf(["Secret"]), user_password="open-me", owner_password="owner")

    with pytest.raises(EncryptedPdfError):
        render_page(locked, 0, dpi=OCR_DPI, max_pixels=NO_PIXEL_LIMIT)


def test_rendering_a_broken_page_is_reported_as_damaged() -> None:
    pdf = make_pdf(["Page one", "Page two"])
    broken = pdf.replace(b"/Kids [4 0 R 6 0 R]", b"/Kids [4 0 R 99 0 R]")

    with pytest.raises(CorruptPdfError, match="damaged"):
        render_page(broken, 1, dpi=OCR_DPI, max_pixels=NO_PIXEL_LIMIT)


# --- image coverage -----------------------------------------------------------------

LETTER_WIDTH, LETTER_HEIGHT = 612, 792


def _coverage(page: PdfPage) -> float:
    coverage = extract_text_layer(make_pdf([page]))[0].image_coverage
    assert coverage is not None  # measured on every page by default
    return coverage


def _photo() -> Image.Image:
    return Image.new("L", (20, 20), "gray")


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        pytest.param("Typed text only", 0.0, id="text-only"),
        pytest.param(None, 0.0, id="blank"),
        pytest.param(_photo(), 1.0, id="full-page-scan"),
        pytest.param(
            ImagePage(_photo(), boxes=((0, 0, LETTER_WIDTH // 2, LETTER_HEIGHT // 2),)),
            0.25,
            id="quarter-page-photo",
        ),
        pytest.param(
            ImagePage(_photo(), boxes=((LETTER_WIDTH // 2, 0, LETTER_WIDTH, LETTER_HEIGHT),)),
            0.5,
            id="image-half-off-the-page",
        ),
    ],
)
def test_measures_how_much_of_the_page_is_image(page: PdfPage, expected: float) -> None:
    assert _coverage(page) == pytest.approx(expected, abs=0.01)


def test_adds_up_a_scan_stored_as_several_strips() -> None:
    half = LETTER_HEIGHT // 2
    strips = ImagePage(_photo(), boxes=((0, half, LETTER_WIDTH, half), (0, 0, LETTER_WIDTH, half)))

    assert _coverage(strips) == pytest.approx(1.0, abs=0.01)


@pytest.mark.parametrize("form_depth", [1, 3])
def test_measures_images_drawn_inside_forms(form_depth: int) -> None:
    # Inside a form, PDFium reports bounds in the form's own coordinates (a unit square here),
    # which would read as a tiny image without the form's matrix.
    full_page = ImagePage(_photo(), form_depth=form_depth)
    quarter = ImagePage(
        _photo(),
        boxes=((0, 0, LETTER_WIDTH // 2, LETTER_HEIGHT // 2),),
        form_depth=form_depth,
    )

    assert _coverage(full_page) == pytest.approx(1.0, abs=0.01)
    assert _coverage(quarter) == pytest.approx(0.25, abs=0.01)


def test_page_with_no_visible_area_has_no_coverage() -> None:
    # A crop box outside the media box leaves nothing visible: PDFium reports an empty box.
    pdf = make_pdf([_photo()])
    outside = pdf.replace(
        b"/MediaBox [0 0 612 792]", b"/MediaBox [0 0 612 792] /CropBox [1000 1000 1100 1100]"
    )
    assert outside != pdf

    assert extract_text_layer(outside)[0].image_coverage == 0.0


def test_measures_coverage_only_on_the_pages_asked_for() -> None:
    pdf = make_pdf(["A page with plenty of typed text on it", _photo()])

    pages = extract_text_layer(pdf, measure_coverage=lambda text: not text)

    assert [page.image_coverage for page in pages] == [None, pytest.approx(1.0, abs=0.01)]
