"""Decode PNG and JPEG files and prepare them for OCR with Pillow (MIT-CMU)."""

from io import BytesIO

from PIL import Image, ImageOps

from app.services.extraction.errors import ImageTooLargeError, UnreadableImageError

# Only the formats the app accepts: Pillow never runs its other decoders on downloaded bytes.
ACCEPTED_FORMATS = ("PNG", "JPEG")

PIXELS_PER_MEGAPIXEL = 1_000_000
# Above any phone photo or a 600 dpi A4 scan (35 megapixels). Decoded, a 50-megapixel RGB
# image already takes 150 MB. The limit is checked before decoding, so it also stops
# decompression bombs: small files that decode to gigabytes of pixels.
MAX_IMAGE_PIXELS = 50 * PIXELS_PER_MEGAPIXEL

# Modes Tesseract reads as they are: black and white, grayscale, colour.
OCR_MODES = frozenset({"1", "L", "RGB"})
# 16-bit and 32-bit grayscale. A plain conversion to 8 bits clips every value above 255
# to white, so the values are scaled instead.
HIGH_BIT_DEPTH_MODES = frozenset({"I", "I;16", "I;16B", "I;16L", "I;16N"})
SIXTEEN_TO_EIGHT_BIT = 1 / 256
WHITE = (255, 255, 255)


def load_image(content: bytes, *, max_pixels: int = MAX_IMAGE_PIXELS) -> Image.Image:
    """Decode a PNG or JPEG, turned upright and in a mode Tesseract reads.

    Raises ImageTooLargeError above max_pixels, UnreadableImageError when the file is damaged.
    """
    max_megapixels = max_pixels / PIXELS_PER_MEGAPIXEL
    try:
        image = Image.open(BytesIO(content), formats=ACCEPTED_FORMATS)
        # Image.open reads only the header: the size is known before any pixel is decoded.
        if image.width * image.height > max_pixels:
            raise ImageTooLargeError(max_megapixels)
        image.load()
        # Phones store photos sideways and record the rotation in EXIF; OCR needs them upright.
        # In place: otherwise Pillow returns a full copy, even when there is nothing to rotate.
        ImageOps.exif_transpose(image, in_place=True)
    except Image.DecompressionBombError as error:
        # Pillow's own hard limit, which it checks inside Image.open, before ours runs.
        raise ImageTooLargeError(max_megapixels) from error
    except (OSError, SyntaxError, ValueError) as error:
        # Pillow reports damaged files with any of these, depending on the format and the damage.
        raise UnreadableImageError() from error
    return to_ocr_mode(image)


def to_ocr_mode(image: Image.Image) -> Image.Image:
    """Return the image in black and white, grayscale or RGB, the modes Tesseract reads."""
    if image.mode in OCR_MODES:
        return image
    if image.mode in HIGH_BIT_DEPTH_MODES:
        return image.convert("I").point(lambda value: value * SIXTEEN_TO_EIGHT_BIT).convert("L")
    if image.has_transparency_data:
        return _flatten_on_white(image)
    return image.convert("RGB")


def _flatten_on_white(image: Image.Image) -> Image.Image:
    # Transparent pixels usually hold black: dropping the alpha channel would hide black text
    # on a transparent background. Laying the image on white keeps it readable.
    rgba = image.convert("RGBA")
    background = Image.new("RGBA", rgba.size, WHITE)
    return Image.alpha_composite(background, rgba).convert("RGB")
