"""Loading images for OCR: formats, orientation, transparency and colour modes."""

import pytest
from PIL import Image

from app.services.extraction.errors import ImageTooLargeError, UnreadableImageError
from app.services.extraction.images import load_image, to_ocr_mode
from tests.image_factory import (
    EXIF_ROTATE_90_CLOCKWISE,
    encode,
    jpeg_with_exif_orientation,
    png_header_only,
)

BLACK, WHITE = 0, 255


@pytest.mark.parametrize(
    ("image_format", "mode"),
    [("PNG", "RGB"), ("PNG", "L"), ("PNG", "1"), ("JPEG", "RGB"), ("JPEG", "L")],
)
def test_loads_png_and_jpeg_in_a_mode_tesseract_reads(image_format: str, mode: str) -> None:
    content = encode(Image.new(mode, (40, 20)), image_format)

    image = load_image(content)

    assert (image.mode, image.size) == (mode, (40, 20))


def test_loads_multi_picture_jpeg_from_cameras() -> None:
    # Many phones save photos as MPO: a JPEG with extra frames appended.
    first, second = Image.new("RGB", (40, 20), "white"), Image.new("RGB", (40, 20), "black")
    content = encode(first, "MPO", save_all=True, append_images=[second])

    image = load_image(content)

    assert image.size == (40, 20)
    assert image.getpixel((0, 0)) == (255, 255, 255)


def test_turns_photo_upright_from_exif_orientation() -> None:
    content = jpeg_with_exif_orientation(200, 100, EXIF_ROTATE_90_CLOCKWISE)

    assert load_image(content).size == (100, 200)


def test_keeps_black_text_on_a_transparent_background_readable() -> None:
    transparent = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    transparent.putpixel((1, 0), (0, 0, 0, 255))  # one opaque black "text" pixel

    image = load_image(encode(transparent, "PNG"))

    assert image.mode == "RGB"
    assert image.getpixel((0, 0)) == (255, 255, 255)
    assert image.getpixel((1, 0)) == (0, 0, 0)


def test_flattens_palette_transparency_on_white() -> None:
    palette = Image.new("P", (2, 1))
    palette.putpalette([0, 0, 0, 0, 0, 0])  # both entries black, entry 0 transparent
    palette.putpixel((1, 0), 1)

    image = load_image(encode(palette, "PNG", transparency=0))

    assert image.getpixel((0, 0)) == (255, 255, 255)
    assert image.getpixel((1, 0)) == (0, 0, 0)


def test_scales_16_bit_grayscale_instead_of_clipping_it() -> None:
    sixteen_bit = Image.new("I;16", (3, 1))
    for x, value in enumerate([0, 32768, 65535]):
        sixteen_bit.putpixel((x, 0), value)

    image = load_image(encode(sixteen_bit, "PNG"))

    assert image.mode == "L"
    assert [image.getpixel((x, 0)) for x in range(3)] == [BLACK, 128, WHITE]


def test_converts_cmyk_jpeg_to_rgb() -> None:
    content = encode(Image.new("CMYK", (8, 8), (0, 0, 0, 0)), "JPEG")

    image = load_image(content)

    assert image.mode == "RGB"
    assert image.getpixel((0, 0)) == (255, 255, 255)


def test_to_ocr_mode_keeps_supported_modes_unchanged() -> None:
    grayscale = Image.new("L", (4, 4))

    assert to_ocr_mode(grayscale) is grayscale


# --- refused images -------------------------------------------------------------


def test_refuses_image_above_the_pixel_limit_before_decoding_it() -> None:
    with pytest.raises(ImageTooLargeError, match="the limit is 50 megapixels"):
        load_image(png_header_only(10_000, 6_000))  # 60 megapixels


def test_refuses_decompression_bomb_beyond_pillow_hard_limit() -> None:
    with pytest.raises(ImageTooLargeError):
        load_image(png_header_only(20_000, 20_000))  # 400 megapixels


def test_pixel_limit_is_configurable() -> None:
    content = encode(Image.new("L", (100, 100)), "PNG")

    with pytest.raises(ImageTooLargeError, match=r"the limit is 0\.005 megapixels"):
        load_image(content, max_pixels=5_000)


def test_accepts_image_exactly_at_the_pixel_limit() -> None:
    content = encode(Image.new("L", (100, 50)), "PNG")

    assert load_image(content, max_pixels=5_000).size == (100, 50)


def _truncated(content: bytes) -> bytes:
    return content[: len(content) // 2]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\x89PNG\r\n\x1a\nnot really a png", id="png-signature-only"),
        pytest.param(_truncated(encode(Image.new("RGB", (64, 64), "red"), "PNG")), id="cut-png"),
        pytest.param(_truncated(encode(Image.effect_noise((64, 64), 50), "JPEG")), id="cut-jpeg"),
        pytest.param(encode(Image.new("RGB", (8, 8)), "GIF"), id="gif"),
        pytest.param(encode(Image.new("RGB", (8, 8)), "BMP"), id="bmp"),
    ],
)
def test_reports_damaged_or_unsupported_files_as_unreadable(content: bytes) -> None:
    with pytest.raises(UnreadableImageError, match="save it again as PNG or JPEG"):
        load_image(content)
