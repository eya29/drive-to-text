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
