"""Build images in tests, so no binary fixtures are committed."""

import struct
import zlib
from io import BytesIO
from typing import Any

from PIL import Image

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXIF_ORIENTATION_TAG = 0x0112
# EXIF orientation 6: the camera was turned a quarter turn, the image must be rotated
# 90 degrees clockwise to be upright.
EXIF_ROTATE_90_CLOCKWISE = 6


def encode(image: Image.Image, image_format: str, **params: Any) -> bytes:
    """Return the image saved in the given format (PNG, JPEG, MPO...)."""
    output = BytesIO()
    image.save(output, image_format, **params)
    return output.getvalue()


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
