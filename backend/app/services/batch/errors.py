"""Errors raised by the batch runner.

Messages are written for the end user: they say what went wrong and how to fix it.
A batch that can't start raises one of these. Once it has started, a file that fails is
reported in that file's status instead, so the other files carry on.
"""


class BatchError(Exception):
    """Base class for every batch error."""


class EmptyBatchError(BatchError):
    def __init__(self) -> None:
        super().__init__("No file was selected. Select at least one file and try again.")


class TooManyFilesError(BatchError):
    def __init__(self, max_files: int, selected: int) -> None:
        super().__init__(
            f"{selected} files were selected, but at most {max_files} can be processed at once. "
            "Select fewer files and try again."
        )
        self.max_files = max_files
        self.selected = selected


class InvalidSelectionError(BatchError):
    """A selected file's ID or resource key is not shaped like Drive's.

    The browser sent something no Drive listing returns. The message never repeats the value:
    it can be anything, of any length.
    """

    def __init__(self) -> None:
        super().__init__(
            "The selection contains a file that is not from this folder. Reload the folder, "
            "select the files again and try again."
        )


class NoLanguageSelectedError(BatchError):
    def __init__(self) -> None:
        super().__init__(
            "No OCR language was selected. Select the languages of your documents and try again."
        )


class UnexpectedFileError(BatchError):
    """A file failed for a reason the app does not expect: a bug, not a problem with the file.

    Never raised to the caller: its message becomes the failed file's error, and the real
    cause goes to the logs.
    """

    def __init__(self) -> None:
        super().__init__(
            "Something went wrong on the server while reading this file. Try again, and if it "
            "keeps failing, contact the administrator."
        )
