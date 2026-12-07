"""Build images in tests, so no binary fixtures are committed."""

import struct
import zlib
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Fonts with Latin, accented and Arabic letters: DejaVu Sans on Linux (fonts-dejavu-core,
# installed in CI), Arial on Windows and macOS.
FONT_CANDIDATES = (
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
)
FONT_SIZE = 40
TEXT_MARGIN = 40
LINE_SPACING = 20
EXIF_ORIENTATION_TAG = 0x0112
# EXIF orientation 6: the camera was turned a quarter turn, the image must be rotated
# 90 degrees clockwise to be upright.
EXIF_ROTATE_90_CLOCKWISE = 6


def encode(image: Image.Image, image_format: str, **params: Any) -> bytes:
    """Return the image saved in the given format (PNG, JPEG, MPO...)."""
    output = BytesIO()
    image.save(output, image_format, **params)
    return output.getvalue()


def find_font() -> Path | None:
    return next((path for path in FONT_CANDIDATES if path.is_file()), None)


def text_image(lines: Sequence[str], mode: str = "L") -> Image.Image:
    """Black text on a white page, one entry per line, like a clean scan."""
    font_path = find_font()
    if font_path is None:
        raise RuntimeError(f"no test font found, looked for: {FONT_CANDIDATES}")
    font = ImageFont.truetype(font_path, FONT_SIZE)
    line_height = FONT_SIZE + LINE_SPACING
    width = max(round(font.getlength(line)) for line in lines) + 2 * TEXT_MARGIN
    height = len(lines) * line_height + 2 * TEXT_MARGIN
    image = Image.new(mode, (width, height), "white")
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        draw.text((TEXT_MARGIN, TEXT_MARGIN + number * line_height), line, font=font, fill="black")
    return image


def jpeg_with_exif_orientation(width: int, height: int, orientation: int) -> bytes:
    exif = Image.Exif()
    exif[EXIF_ORIENTATION_TAG] = orientation
    return encode(Image.new("RGB", (width, height), "white"), "JPEG", exif=exif)


def png_header_only(width: int, height: int) -> bytes:
    """A PNG that declares a size but holds no pixels: enough for Image.open to read its size.

    Used to test size limits without allocating a huge image.
    """
    # 8-bit grayscale, default compression, filter and interlace.
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return PNG_SIGNATURE + _chunk(b"IHDR", header) + _chunk(b"IDAT", b"") + _chunk(b"IEND", b"")


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data)
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)
