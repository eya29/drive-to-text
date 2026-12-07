"""Errors raised while extracting text from a file.

Messages are written for the end user: they say what is wrong with the file and how to fix it.
"""


class ExtractionError(Exception):
    """Base class for every extraction error."""


class EncryptedPdfError(ExtractionError):
    """The PDF needs a password, or uses an encryption PDFium can't open (certificates)."""

    def __init__(self) -> None:
        super().__init__(
            "This PDF is password-protected or encrypted. "
            "Remove the protection, upload the new copy and try again."
        )


class CorruptPdfError(ExtractionError):
    def __init__(self) -> None:
        super().__init__(
            "This PDF is damaged and cannot be opened. Open it in a PDF viewer, save or "
            "export it again as a PDF, upload the new copy and try again."
        )


class UnreadableImageError(ExtractionError):
    def __init__(self) -> None:
        super().__init__(
            "This image is damaged or isn't a real PNG or JPEG file. Open it in an image "
            "viewer, save it again as PNG or JPEG, upload the new copy and try again."
        )


class ImageTooLargeError(ExtractionError):
    def __init__(self, max_megapixels: float) -> None:
        super().__init__(
            f"This image is too large to read: the limit is {max_megapixels:g} megapixels. "
            "Reduce its size, upload the new copy and try again."
        )


class OcrUnavailableError(ExtractionError):
    """The server can't run OCR: Tesseract or a language pack is missing. Not the file's fault."""

    def __init__(self, reason: str) -> None:
        super().__init__(
            f"Text recognition (OCR) is not available on the server: {reason}. "
            "Contact the administrator."
        )


class OcrTimeoutError(ExtractionError):
    """OCR of an image, or of a scanned PDF page, ran past the time limit."""

    def __init__(self, timeout_seconds: float) -> None:
        super().__init__(
            f"Text recognition took longer than {timeout_seconds:g} seconds and was stopped. "
            "Try a smaller or sharper image or scan."
        )


class OcrFailedError(ExtractionError):
    """Tesseract exited with an error. `detail` holds its own message, for the logs."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            "Text recognition failed on this file. Open it, save it again, upload the new copy "
            "and try again."
        )
        self.detail = detail


class UnsupportedFileError(ExtractionError):
    """The content is not a PDF, PNG or JPEG, whatever the file's name or reported type."""

    def __init__(self) -> None:
        super().__init__(
            "This file is not a real PDF, PNG or JPEG, whatever its name says. Convert it to "
            "one of these formats, upload the new copy and try again."
        )
