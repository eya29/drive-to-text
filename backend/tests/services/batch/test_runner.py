"""BatchRunner with a fake file source and a fake extractor: statuses, isolation, limits."""

import asyncio
import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field

import pytest

from app.services.batch.errors import (
    EmptyBatchError,
    InvalidSelectionError,
    NoLanguageSelectedError,
    TooManyFilesError,
)
from app.services.batch.models import FileRequest, FileStatus, FileUpdate
from app.services.batch.runner import BatchRunner
from app.services.drive.errors import DriveError, FileNotAccessibleError, FileTooLargeError
from app.services.drive.models import DriveFile, SupportedMimeType
from app.services.extraction.errors import CorruptPdfError, OcrFailedError
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.sniff import FileKind

pytestmark = pytest.mark.anyio

LANGUAGES = (OcrLanguage.FRENCH, OcrLanguage.ENGLISH)
MAX_FILE_BYTES = 1000


def _file_id(number: int) -> str:
    return f"1FileId{number:04d}AbCdEfGhIjKl"


@dataclass
class FakeSource:
    """Serves files named after their ID, whose content is their name, unless told to fail."""

    lookup_errors: dict[str, DriveError] = field(default_factory=dict)
    download_errors: dict[str, DriveError] = field(default_factory=dict)
    # While set, downloads wait for it: lets a test hold files in progress.
    gate: asyncio.Event | None = None
    downloads: list[tuple[str, int]] = field(default_factory=list)
    resource_keys: dict[str, str | None] = field(default_factory=dict)
    active: int = 0
    most_active: int = 0
    cancelled: int = 0

    async def get_file(self, file_id: str, *, resource_key: str | None = None) -> DriveFile:
        self.resource_keys[file_id] = resource_key
        if file_id in self.lookup_errors:
            raise self.lookup_errors[file_id]
        return DriveFile(
            id=file_id, name=f"{file_id}.pdf", mime_type=SupportedMimeType.PDF, size_bytes=10
        )

    async def download(self, file: DriveFile, *, max_bytes: int) -> bytes:
        self.downloads.append((file.id, max_bytes))
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        try:
            if self.gate is not None:
                await self.gate.wait()
            await asyncio.sleep(0.01)  # lets the other files start, if they may
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.active -= 1
        if file.id in self.download_errors:
            raise self.download_errors[file.id]
        return file.name.encode()


@dataclass
class FakeExtractor:
    """Returns the content as the text of one page, or raises the error set for it."""

    errors: dict[bytes, Exception] = field(default_factory=dict)
    languages: list[tuple[OcrLanguage, ...]] = field(default_factory=list)
    # While set, extraction waits for it: lets a test hold a file in its worker thread.
    gate: threading.Event | None = None
    started: threading.Event = field(default_factory=threading.Event)

    def extract(self, content: bytes, languages: Sequence[OcrLanguage]) -> ExtractionResult:
        self.languages.append(tuple(languages))
        self.started.set()
        if self.gate is not None:
            self.gate.wait(timeout=5)
        if content in self.errors:
            raise self.errors[content]
        page = PageText(index=0, method=ExtractionMethod.PDF_PARSER, text=content.decode())
        return ExtractionResult(kind=FileKind.PDF, pages=(page,))


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def extractor() -> FakeExtractor:
    return FakeExtractor()


@pytest.fixture
def runner(source: FakeSource, extractor: FakeExtractor) -> BatchRunner:
    return BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES)


def _requests(count: int) -> list[FileRequest]:
    return [FileRequest(id=_file_id(number)) for number in range(count)]


async def _collect(runner: BatchRunner, files: Sequence[FileRequest]) -> list[FileUpdate]:
    return [update async for update in runner.run(files, LANGUAGES)]


def _final(updates: list[FileUpdate]) -> dict[str, FileUpdate]:
    """The last update of each file."""
    return {update.file_id: update for update in updates if update.status.is_final}


async def test_every_file_is_pending_first_then_processing_then_done(runner: BatchRunner) -> None:
    files = _requests(3)

    updates = await _collect(runner, files)

    assert updates[:3] == [FileUpdate(file.id, FileStatus.PENDING) for file in files]
    for file in files:
        statuses = [update.status for update in updates if update.file_id == file.id]
        assert statuses == [FileStatus.PENDING, FileStatus.PROCESSING, FileStatus.DONE]


async def test_done_file_carries_its_name_and_text(runner: BatchRunner) -> None:
    file_id = _file_id(1)

    updates = await _collect(runner, [FileRequest(id=file_id)])

    done = _final(updates)[file_id]
    assert done.name == f"{file_id}.pdf"
    assert done.result is not None
    assert done.result.text == f"{file_id}.pdf"
    assert done.error is None


async def test_a_failed_download_does_not_stop_the_other_files(
    runner: BatchRunner, source: FakeSource
) -> None:
    files = _requests(3)
    source.download_errors[files[1].id] = FileTooLargeError(MAX_FILE_BYTES, 5000)

    final = _final(await _collect(runner, files))

    assert [final[file.id].status for file in files] == [
        FileStatus.DONE,
        FileStatus.FAILED,
        FileStatus.DONE,
    ]
    failed = final[files[1].id]
    assert failed.error == str(FileTooLargeError(MAX_FILE_BYTES, 5000))
    assert failed.name == f"{files[1].id}.pdf"
    assert failed.result is None


async def test_a_file_drive_cannot_find_fails_without_a_name(
    runner: BatchRunner, source: FakeSource
) -> None:
    [file] = _requests(1)
    source.lookup_errors[file.id] = FileNotAccessibleError()

    failed = _final(await _collect(runner, [file]))[file.id]

    assert failed.status is FileStatus.FAILED
    assert failed.name is None
    assert failed.error == str(FileNotAccessibleError())
    assert source.downloads == []


async def test_a_file_that_cannot_be_read_fails_with_the_reason(
    runner: BatchRunner, extractor: FakeExtractor
) -> None:
    [file] = _requests(1)
    extractor.errors[f"{file.id}.pdf".encode()] = CorruptPdfError()

    failed = _final(await _collect(runner, [file]))[file.id]

    assert failed.status is FileStatus.FAILED
    assert failed.error == str(CorruptPdfError())


async def test_ocr_failure_details_go_to_the_logs_not_to_the_user(
    runner: BatchRunner, extractor: FakeExtractor, caplog: pytest.LogCaptureFixture
) -> None:
    [file] = _requests(1)
    extractor.errors[f"{file.id}.pdf".encode()] = OcrFailedError("Error in pixReadMem")

    with caplog.at_level(logging.INFO):
        failed = _final(await _collect(runner, [file]))[file.id]

    assert failed.error == str(OcrFailedError("Error in pixReadMem"))
    assert "pixReadMem" not in (failed.error or "")
    assert "pixReadMem" in caplog.text


async def test_an_unexpected_error_fails_the_file_with_a_generic_message_and_is_logged(
    runner: BatchRunner, extractor: FakeExtractor, caplog: pytest.LogCaptureFixture
) -> None:
    files = _requests(2)
    extractor.errors[f"{files[0].id}.pdf".encode()] = RuntimeError("internal detail")

    final = _final(await _collect(runner, files))

    failed = final[files[0].id]
    assert failed.status is FileStatus.FAILED
    assert failed.error is not None
    assert failed.error.startswith("Something went wrong on the server")
    assert "internal detail" not in failed.error
    assert "internal detail" in caplog.text
    assert final[files[1].id].status is FileStatus.DONE


async def test_files_are_processed_at_the_same_time_up_to_the_limit(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)

    final = _final(await _collect(runner, _requests(5)))

    assert len(final) == 5
    assert source.most_active == 2


async def test_the_limit_is_shared_by_batches_running_at_once(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=1)
    first, second = _requests(2), [FileRequest(id=_file_id(number)) for number in (8, 9)]

    await asyncio.gather(_collect(runner, first), _collect(runner, second))

    assert source.most_active == 1


async def test_a_second_batch_does_not_wait_for_the_whole_first_batch(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)
    started: list[str] = []

    async def run_batch(files: list[FileRequest]) -> None:
        async for update in runner.run(files, LANGUAGES):
            if update.status is FileStatus.PROCESSING:
                started.append(update.file_id)

    late_file = FileRequest(id=_file_id(99))

    async def run_late_batch() -> None:
        await asyncio.sleep(0)  # starts once the first batch has queued its files
        await run_batch([late_file])

    await asyncio.gather(run_batch(_requests(10)), run_late_batch())

    # Takes the next free slot, right after the two files already running.
    assert started.index(late_file.id) == 2


async def test_a_closed_batch_keeps_its_slot_until_its_thread_ends(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    extractor.gate = threading.Event()
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=1)
    async with aclosing(runner.run(_requests(1), LANGUAGES)) as closed_early:
        async for update in closed_early:
            if update.status is FileStatus.PROCESSING:
                break
        await asyncio.to_thread(extractor.started.wait, 5)  # the file is in its thread

    seen: list[FileUpdate] = []

    async def next_batch() -> None:
        seen.extend(await _collect(runner, [FileRequest(id=_file_id(9))]))

    next_batch_task = asyncio.create_task(next_batch())
    await asyncio.sleep(0.05)
    assert source.downloads == [(_file_id(0), MAX_FILE_BYTES)]  # still waiting for the slot

    extractor.gate.set()
    await next_batch_task

    assert seen[-1].status is FileStatus.DONE


async def test_a_file_selected_twice_is_processed_once(
    runner: BatchRunner, source: FakeSource
) -> None:
    [file] = _requests(1)

    updates = await _collect(runner, [file, file])

    assert [update.status for update in updates] == [
        FileStatus.PENDING,
        FileStatus.PROCESSING,
        FileStatus.DONE,
    ]
    assert len(source.downloads) == 1


async def test_passes_the_size_limit_resource_key_and_languages_on(
    runner: BatchRunner, source: FakeSource, extractor: FakeExtractor
) -> None:
    file = FileRequest(id=_file_id(1), resource_key="0-AbCdEf")

    await _collect(runner, [file])

    assert source.resource_keys == {file.id: "0-AbCdEf"}
    assert source.downloads == [(file.id, MAX_FILE_BYTES)]
    assert extractor.languages == [LANGUAGES]


async def test_closing_the_updates_early_stops_the_files_in_progress(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    source.gate = asyncio.Event()  # never set: downloads wait until cancelled
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)

    async with aclosing(runner.run(_requests(4), LANGUAGES)) as updates:
        async for update in updates:
            if update.status is FileStatus.PROCESSING:
                await asyncio.sleep(0.01)  # both slots are now taken
                break

    assert source.cancelled == 2
    assert len(source.downloads) == 2  # the two files still pending never started


# --- a batch that can't start -------------------------------------------------------


def test_an_empty_selection_is_refused(runner: BatchRunner) -> None:
    with pytest.raises(EmptyBatchError, match="No file was selected"):
        runner.run([], LANGUAGES)


def test_too_many_files_are_refused_before_any_work(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_files=2)

    with pytest.raises(TooManyFilesError, match="3 files were selected, but at most 2"):
        runner.run(_requests(3), LANGUAGES)


def test_files_selected_twice_count_once_towards_the_limit(
    source: FakeSource, extractor: FakeExtractor
) -> None:
    runner = BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES, max_files=2)
    files = _requests(2)

    runner.run([*files, *files], LANGUAGES)  # does not raise


@pytest.mark.parametrize(
    "request_",
    [
        pytest.param(FileRequest(id="1FileId\nFAKE LOG LINE: admin"), id="line-break"),
        pytest.param(FileRequest(id="../about"), id="path"),
        pytest.param(FileRequest(id="short"), id="too-short"),
        pytest.param(FileRequest(id="A" * 101), id="too-long"),
        pytest.param(FileRequest(id=_file_id(1), resource_key="0-key\r\nX-Evil: 1"), id="key"),
        pytest.param(FileRequest(id=_file_id(1), resource_key=""), id="empty-key"),
    ],
)
def test_a_malformed_file_id_or_key_refuses_the_batch_before_any_work(
    runner: BatchRunner, source: FakeSource, request_: FileRequest
) -> None:
    files = [FileRequest(id=_file_id(0)), request_]

    with pytest.raises(InvalidSelectionError) as raised:
        runner.run(files, LANGUAGES)

    assert request_.id not in str(raised.value)
    assert source.resource_keys == {}


async def test_a_resource_key_from_drive_is_accepted(runner: BatchRunner) -> None:
    file = FileRequest(id=_file_id(1), resource_key="0-AbCd_Ef-12")

    final = _final(await _collect(runner, [file]))

    assert final[file.id].status is FileStatus.DONE


def test_a_batch_without_an_ocr_language_is_refused(runner: BatchRunner) -> None:
    with pytest.raises(NoLanguageSelectedError, match="No OCR language"):
        runner.run(_requests(1), [])


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (
            lambda source, extractor: BatchRunner(
                source, extractor, max_file_bytes=1, max_concurrent_files=0
            ),
            "max_concurrent_files must be at least 1",
        ),
        (
            lambda source, extractor: BatchRunner(source, extractor, max_file_bytes=1, max_files=0),
            "max_files must be at least 1",
        ),
    ],
)
def test_limits_that_would_process_nothing_are_refused(
    source: FakeSource,
    extractor: FakeExtractor,
    build: Callable[[FakeSource, FakeExtractor], BatchRunner],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        build(source, extractor)
