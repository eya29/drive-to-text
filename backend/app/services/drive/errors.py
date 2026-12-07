"""Errors raised while reading a public Drive folder.

Every message is written for the end user: it says what went wrong and how to fix it.
The API layer shows `str(error)` as is.
"""


class DriveError(Exception):
    """Base class for every Drive error."""


class InvalidDriveUrlError(DriveError):
    """The text is not a usable Google Drive folder link."""


class InvalidFolderIdError(InvalidDriveUrlError):
    """The folder ID does not have the shape of a Drive ID (truncated or edited link)."""

    def __init__(self) -> None:
        super().__init__("The folder ID in this link looks incomplete. Copy the link again.")


class FolderNotAccessibleError(DriveError):
    """The folder is private, in the trash or never existed (the API can't tell them apart)."""

    def __init__(self) -> None:
        super().__init__(
            "This folder doesn't exist or isn't shared publicly. Check the link, and in Google "
            "Drive set the folder's General access to 'Anyone with the link'."
        )


class FileNotAccessibleError(DriveError):
    def __init__(self) -> None:
        super().__init__("This file is private, in the trash or no longer exists in Google Drive.")


class NotAFolderError(DriveError):
    def __init__(self) -> None:
        super().__init__(
            "This link points to a file, not a folder. "
            "Paste the link of the folder that contains it."
        )


class DriveConfigurationError(DriveError):
    """The server's API key is missing, invalid or not allowed to call the Drive API.

    This is an operator problem, not a user problem: the message points to the setup guide.
    """

    def __init__(self) -> None:
        super().__init__(
            "The server's Google Drive API key is invalid or not enabled for the Drive API. "
            "See docs/drive-api-key.md."
        )


class DriveQuotaExceededError(DriveError):
    """A daily quota is used up (for the API key, or downloads of one file).

    Not retried: it lasts hours, not seconds.
    """

    def __init__(self) -> None:
        super().__init__(
            "Google Drive's usage limit has been reached for now. Try again in a few hours."
        )


class DriveAccessDeniedError(DriveError):
    def __init__(self) -> None:
        super().__init__("Google Drive refused access to this item.")


class RetryableDriveError(DriveError):
    """An error that usually goes away on its own: worth retrying after a short wait."""

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        # Wait time requested by Google through the Retry-After header, if it sent one.
        self.retry_after_seconds = retry_after_seconds


class DriveRateLimitedError(RetryableDriveError):
    def __init__(self, retry_after_seconds: float | None = None) -> None:
        super().__init__(
            "Google Drive is limiting requests right now. Try again in a minute.",
            retry_after_seconds,
        )


class DriveUnavailableError(RetryableDriveError):
    def __init__(self, retry_after_seconds: float | None = None) -> None:
        super().__init__(
            "Google Drive could not be reached. Try again in a moment.", retry_after_seconds
        )


class InvalidFileIdError(DriveError):
    def __init__(self) -> None:
        super().__init__("This file ID is not a valid Google Drive ID.")


class UnsupportedFileTypeError(DriveError):
    def __init__(self, file_name: str) -> None:
        super().__init__(f"'{file_name}' is not a PDF, PNG or JPEG file.")


class FileTooLargeError(DriveError):
    def __init__(self, max_bytes: int, size_bytes: int | None = None) -> None:
        limit = _format_megabytes(max_bytes)
        if size_bytes is None:
            message = f"This file is larger than the {limit} limit."
        else:
            message = f"This file is {_format_megabytes(size_bytes)}, above the {limit} limit."
        super().__init__(message)
        self.max_bytes = max_bytes
        self.size_bytes = size_bytes


def _format_megabytes(size_bytes: int) -> str:
    return f"{size_bytes / (1024 * 1024):.1f} MB"


class UnexpectedDriveResponseError(DriveError):
    def __init__(self, detail: str) -> None:
        super().__init__(f"Google Drive sent an unexpected response ({detail}).")
