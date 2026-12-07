"""Where a batch stands: each file's latest update, in the order the files were selected."""

from app.services.batch.models import FileStatus, FileUpdate


class BatchProgress:
    """Keeps each file's latest update, in selection order, and counts the outcomes.

    Fed every update a batch sends, it holds every file's final result once the batch ends:
    what the JSON export is made of.
    """

    def __init__(self) -> None:
        # Every file's first update is PENDING, sent in selection order; later updates
        # replace its value and keep its place.
        self._latest: dict[str, FileUpdate] = {}

    def record(self, update: FileUpdate) -> None:
        self._latest[update.file_id] = update

    @property
    def files(self) -> list[FileUpdate]:
        return list(self._latest.values())

    def count(self, status: FileStatus) -> int:
        return sum(update.status is status for update in self._latest.values())
