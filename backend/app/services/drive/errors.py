"""Errors raised while reading a public Drive folder.

Every message is written for the end user: it says what went wrong and how to fix it.
The API layer shows `str(error)` as is.
"""


class DriveError(Exception):
    """Base class for every Drive error."""


class InvalidDriveUrlError(DriveError):
    """The text is not a usable Google Drive folder link."""
