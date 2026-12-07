"""Errors raised while extracting text from a file.

Messages are written for the end user: they say what is wrong with the file.
"""


class ExtractionError(Exception):
    """Base class for every extraction error."""


class EncryptedPdfError(ExtractionError):
    def __init__(self) -> None:
        super().__init__("This PDF is password-protected. Remove the password and try again.")


class CorruptPdfError(ExtractionError):
    def __init__(self) -> None:
        super().__init__("This PDF is damaged and cannot be opened.")
