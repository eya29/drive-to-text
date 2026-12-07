"""BatchProgress: the latest update per file, in selection order, and the outcome counts."""

from app.services.batch.models import FileStatus, FileUpdate
from app.services.batch.progress import BatchProgress

PENDING, PROCESSING = FileStatus.PENDING, FileStatus.PROCESSING
DONE, FAILED = FileStatus.DONE, FileStatus.FAILED


def _progress(*updates: tuple[str, FileStatus]) -> BatchProgress:
    progress = BatchProgress()
    for file_id, status in updates:
        progress.record(FileUpdate(file_id=file_id, status=status))
    return progress


def test_keeps_only_each_files_latest_update() -> None:
    progress = _progress(("a", PENDING), ("a", PROCESSING), ("a", DONE))

    assert [(update.file_id, update.status) for update in progress.files] == [("a", DONE)]


def test_files_stay_in_the_order_they_were_selected_whatever_order_they_end_in() -> None:
    progress = _progress(
        ("c", PENDING), ("b", PENDING), ("a", PENDING), ("a", DONE), ("b", FAILED), ("c", DONE)
    )

    assert [update.file_id for update in progress.files] == ["c", "b", "a"]


def test_counts_the_files_in_each_status() -> None:
    progress = _progress(("a", DONE), ("b", FAILED), ("c", DONE), ("d", PROCESSING))

    assert (progress.count(DONE), progress.count(FAILED), progress.count(PENDING)) == (2, 1, 0)


def test_starts_empty() -> None:
    progress = BatchProgress()

    assert progress.files == []
    assert progress.count(DONE) == 0
