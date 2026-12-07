"""What a batch takes in (the files to process) and gives out (status updates per file)."""

from dataclasses import dataclass
from enum import StrEnum

from app.services.extraction.models import ExtractionResult


class FileStatus(StrEnum):
    PENDING = "pending"  # waiting for a free worker
    PROCESSING = "processing"  # downloading or extracting
    DONE = "done"  # text extracted; it may be empty, with a warning
    FAILED = "failed"  # see the update's error

    @property
    def is_final(self) -> bool:
        return self in {FileStatus.DONE, FileStatus.FAILED}


@dataclass(frozen=True)
class FileRequest:
    """A file selected by the user. Its name, type and size are fetched from Drive itself."""

    id: str
    # Needed to read files from links shared before 2021; None for most files.
    resource_key: str | None = None


@dataclass(frozen=True)
class FileUpdate:
    """A file's new status. The last update of every file is DONE or FAILED."""

    file_id: str
    status: FileStatus
    name: str | None = None  # known once Drive has answered: on DONE, and on most FAILED
    result: ExtractionResult | None = None  # on DONE
    error: str | None = None  # on FAILED, written for the user
