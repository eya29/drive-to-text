"""BatchRunner with the real Drive client and the real extraction router.

Only Google is replaced: respx serves each file's metadata and content (tests.drive_files).
Files are PDFs with a text layer, so no test here waits for OCR.
"""

import asyncio
import logging
import threading
from collections.abc import Callable, Sequence
from contextlib import aclosing

import httpx
import pytest
import respx

from app.services.batch.errors import (
    EmptyBatchError,
    InvalidSelectionError,
    NoLanguageSelectedError,
    TooManyFilesError,
)
from app.services.batch.models import FileRequest, FileStatus, FileUpdate
from app.services.batch.runner import BatchRunner
from app.services.drive.client import DriveClient
from app.services.drive.errors import (
    FileNotAccessibleError,
    FileTooLargeError,
    UnexpectedDriveResponseError,
)
from app.services.drive.models import SupportedMimeType
from app.services.extraction.errors import CorruptPdfError, UnsupportedFileError
from app.services.extraction.models import ExtractionMethod, ExtractionResult
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.router import ExtractionRouter
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.drive_files import DriveFiles, file_id, report_text

pytestmark = pytest.mark.anyio

LANGUAGES = (OcrLanguage.FRENCH, OcrLanguage.ENGLISH)
MAX_FILE_BYTES = 1_000_000
RESOURCE_KEYS_HEADER = "X-Goog-Drive-Resource-Keys"


@pytest.fixture
def http_client() -> httpx.AsyncClient:
    # Never closed: respx answers every request, so it never opens a connection.
    return httpx.AsyncClient()


@pytest.fixture
def drive(http_client: httpx.AsyncClient) -> DriveClient:
    return DriveClient(http_client, "test-api-key")


@pytest.fixture
def extractor() -> ExtractionRouter:
    return ExtractionRouter(TesseractOcrEngine())


@pytest.fixture
def drive_files(respx_mock: respx.MockRouter) -> DriveFiles:
    return DriveFiles(respx_mock)


@pytest.fixture
def runner(drive: DriveClient, extractor: ExtractionRouter) -> BatchRunner:
    return BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES)


def _serve(drive_files: DriveFiles, count: int) -> list[FileRequest]:
    """Serve `count` readable files and return the requests that select them."""
    requests = [FileRequest(id=file_id(number)) for number in range(count)]
    for request in requests:
        drive_files.add(request.id)
    return requests


async def _collect(runner: BatchRunner, files: Sequence[FileRequest]) -> list[FileUpdate]:
    return [update async for update in runner.run(files, LANGUAGES)]


def _final(updates: list[FileUpdate]) -> dict[str, FileUpdate]:
    """The last update of each file."""
    return {update.file_id: update for update in updates if update.status.is_final}


async def test_every_file_is_pending_first_then_processing_then_done(
    runner: BatchRunner, drive_files: DriveFiles
) -> None:
    files = _serve(drive_files, 3)

    updates = await _collect(runner, files)

    assert updates[:3] == [FileUpdate(file.id, FileStatus.PENDING) for file in files]
    for file in files:
        statuses = [update.status for update in updates if update.file_id == file.id]
        assert statuses == [FileStatus.PENDING, FileStatus.PROCESSING, FileStatus.DONE]


async def test_done_file_carries_its_name_and_text(
    runner: BatchRunner, drive_files: DriveFiles
) -> None:
    [file] = _serve(drive_files, 1)

    done = _final(await _collect(runner, [file]))[file.id]

    assert done.name == f"{file.id}.pdf"
    assert done.result is not None
    assert done.result.method is ExtractionMethod.PDF_PARSER
    assert done.result.text == report_text(file.id)
    assert done.error is None


async def test_a_failed_file_does_not_stop_the_other_files(
    runner: BatchRunner, drive_files: DriveFiles
) -> None:
    files = _serve(drive_files, 3)
    drive_files.add(files[1].id, size=MAX_FILE_BYTES + 1)

    final = _final(await _collect(runner, files))

    assert [final[file.id].status for file in files] == [
        FileStatus.DONE,
        FileStatus.FAILED,
        FileStatus.DONE,
    ]
    failed = final[files[1].id]
    assert failed.error == str(FileTooLargeError(MAX_FILE_BYTES, MAX_FILE_BYTES + 1))
    assert failed.name == f"{files[1].id}.pdf"
    assert failed.result is None


async def test_a_file_drive_cannot_find_fails_without_a_name(
    runner: BatchRunner, drive_files: DriveFiles
) -> None:
    missing = file_id(1)
    drive_files.answer(missing, httpx.Response(404))

    failed = _final(await _collect(runner, [FileRequest(id=missing)]))[missing]

    assert failed.status is FileStatus.FAILED
    assert failed.name is None
    assert failed.error == str(FileNotAccessibleError())
    assert drive_files.downloads == []


@pytest.mark.parametrize(
    ("content", "mime_type", "error"),
    [
        pytest.param(
            b"%PDF-1.7\nnot a real pdf", SupportedMimeType.PDF, CorruptPdfError(), id="pdf"
        ),
        # An AVIF photo renamed to .png: Drive calls it a PNG, its content says otherwise.
        pytest.param(
            b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00",
            SupportedMimeType.PNG,
            UnsupportedFileError(),
            id="renamed-image",
        ),
    ],
)
async def test_a_file_that_cannot_be_read_fails_with_the_reason(
    runner: BatchRunner,
    drive_files: DriveFiles,
    content: bytes,
    mime_type: SupportedMimeType,
    error: Exception,
) -> None:
    identifier = file_id(1)
    drive_files.add(identifier, content=content, mime_type=mime_type)

    failed = _final(await _collect(runner, [FileRequest(id=identifier)]))[identifier]

    assert failed.status is FileStatus.FAILED
    assert failed.error == str(error)


async def test_details_only_an_operator_can_act_on_go_to_the_logs_not_to_the_user(
    runner: BatchRunner, drive_files: DriveFiles, caplog: pytest.LogCaptureFixture
) -> None:
    identifier = file_id(1)
    drive_files.answer(identifier, httpx.Response(200, text="<html>Google maintenance</html>"))

    with caplog.at_level(logging.INFO):
        failed = _final(await _collect(runner, [FileRequest(id=identifier)]))[identifier]

    assert failed.error == str(UnexpectedDriveResponseError("detail"))
    assert "UnexpectedDriveResponseError (" in caplog.text


async def test_an_unexpected_error_fails_the_file_with_a_generic_message_and_is_logged(
    runner: BatchRunner, drive_files: DriveFiles, caplog: pytest.LogCaptureFixture
) -> None:
    broken, readable = file_id(0), file_id(1)
    drive_files.answer(broken, RuntimeError("internal detail"))
    drive_files.add(readable)

    final = _final(await _collect(runner, [FileRequest(id=broken), FileRequest(id=readable)]))

    failed = final[broken]
    assert failed.status is FileStatus.FAILED
    assert failed.error is not None
    assert failed.error.startswith("Something went wrong on the server")
    assert "internal detail" not in failed.error
    assert "internal detail" in caplog.text
    assert final[readable].status is FileStatus.DONE


async def test_sends_the_resource_key_to_drive(
    runner: BatchRunner, drive_files: DriveFiles, respx_mock: respx.MockRouter
) -> None:
    file = FileRequest(id=file_id(1), resource_key="0-AbCd_Ef-12")
    drive_files.add(file.id)

    final = _final(await _collect(runner, [file]))

    assert final[file.id].status is FileStatus.DONE
    metadata_request = respx_mock.calls[0].request  # the file's type and size, from Drive
    assert metadata_request.headers[RESOURCE_KEYS_HEADER] == f"{file.id}/0-AbCd_Ef-12"


async def test_a_file_selected_twice_is_processed_once(
    runner: BatchRunner, drive_files: DriveFiles
) -> None:
    [file] = _serve(drive_files, 1)

    updates = await _collect(runner, [file, file])

    assert [update.status for update in updates] == [
        FileStatus.PENDING,
        FileStatus.PROCESSING,
        FileStatus.DONE,
    ]
    assert drive_files.downloads == [file.id]


# --- files processed at once ---------------------------------------------------------


async def test_files_are_processed_at_the_same_time_up_to_the_limit(
    drive: DriveClient, extractor: ExtractionRouter, drive_files: DriveFiles
) -> None:
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)

    final = _final(await _collect(runner, _serve(drive_files, 5)))

    assert len(final) == 5
    assert drive_files.most_active == 2


async def test_the_limit_is_shared_by_batches_running_at_once(
    drive: DriveClient, extractor: ExtractionRouter, drive_files: DriveFiles
) -> None:
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=1)
    files = _serve(drive_files, 4)

    await asyncio.gather(_collect(runner, files[:2]), _collect(runner, files[2:]))

    assert drive_files.most_active == 1


async def test_a_second_batch_does_not_wait_for_the_whole_first_batch(
    drive: DriveClient, extractor: ExtractionRouter, drive_files: DriveFiles
) -> None:
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)
    *first_batch, late_file = _serve(drive_files, 11)
    started: list[str] = []

    async def run_batch(files: list[FileRequest]) -> None:
        async for update in runner.run(files, LANGUAGES):
            if update.status is FileStatus.PROCESSING:
                started.append(update.file_id)

    async def run_late_batch() -> None:
        await asyncio.sleep(0)  # starts once the first batch has queued its files
        await run_batch([late_file])

    await asyncio.gather(run_batch(first_batch), run_late_batch())

    # Takes the next free slot, right after the two files already running.
    assert started.index(late_file.id) == 2


class HeldExtractor:
    """The real router, held in its worker thread until `release` is set.

    A thread can't be stopped, so this is the one way to keep a file in its thread on demand.
    """

    def __init__(self, router: ExtractionRouter) -> None:
        self._router = router
        self.release = threading.Event()
        self.started = threading.Event()

    def extract(self, content: bytes, languages: Sequence[OcrLanguage]) -> ExtractionResult:
        self.started.set()
        self.release.wait(timeout=5)
        return self._router.extract(content, languages)


async def test_a_closed_batch_keeps_its_slot_until_its_thread_ends(
    drive: DriveClient, extractor: ExtractionRouter, drive_files: DriveFiles
) -> None:
    held = HeldExtractor(extractor)
    runner = BatchRunner(drive, held, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=1)
    first, second = _serve(drive_files, 2)
    async with aclosing(runner.run([first], LANGUAGES)) as closed_early:
        async for update in closed_early:
            if update.status is FileStatus.PROCESSING:
                break
        await asyncio.to_thread(held.started.wait, 5)  # the file is in its thread

    seen: list[FileUpdate] = []

    async def next_batch() -> None:
        seen.extend(await _collect(runner, [second]))

    next_batch_task = asyncio.create_task(next_batch())
    await asyncio.sleep(0.05)
    assert drive_files.downloads == [first.id]  # the next file still waits for the slot

    held.release.set()
    await next_batch_task

    assert seen[-1].status is FileStatus.DONE


async def test_closing_the_updates_early_stops_the_files_in_progress(
    drive: DriveClient, extractor: ExtractionRouter, drive_files: DriveFiles
) -> None:
    drive_files.gate = asyncio.Event()  # never set: downloads wait until cancelled
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_concurrent_files=2)

    async with aclosing(runner.run(_serve(drive_files, 4), LANGUAGES)) as updates:
        async for update in updates:
            if update.status is FileStatus.PROCESSING:
                await asyncio.sleep(0.05)  # both slots are now taken
                break

    assert drive_files.cancelled == 2
    assert len(drive_files.downloads) == 2  # the two files still pending never started


# --- a batch that can't start -------------------------------------------------------


def _requests(count: int) -> list[FileRequest]:
    return [FileRequest(id=file_id(number)) for number in range(count)]


def test_an_empty_selection_is_refused(runner: BatchRunner) -> None:
    with pytest.raises(EmptyBatchError, match="No file was selected"):
        runner.run([], LANGUAGES)


def test_too_many_files_are_refused_before_any_work(
    drive: DriveClient, extractor: ExtractionRouter
) -> None:
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_files=2)

    with pytest.raises(TooManyFilesError, match="3 files were selected, but at most 2"):
        runner.run(_requests(3), LANGUAGES)


def test_files_selected_twice_count_once_towards_the_limit(
    drive: DriveClient, extractor: ExtractionRouter
) -> None:
    runner = BatchRunner(drive, extractor, max_file_bytes=MAX_FILE_BYTES, max_files=2)
    files = _requests(2)

    runner.run([*files, *files], LANGUAGES)  # does not raise


@pytest.mark.parametrize(
    "request_",
    [
        pytest.param(FileRequest(id="1FileId\nFAKE LOG LINE: admin"), id="line-break"),
        pytest.param(FileRequest(id="../about"), id="path"),
        pytest.param(FileRequest(id="short"), id="too-short"),
        pytest.param(FileRequest(id="A" * 101), id="too-long"),
        pytest.param(FileRequest(id=file_id(1), resource_key="0-key\r\nX-Evil: 1"), id="key"),
        pytest.param(FileRequest(id=file_id(1), resource_key=""), id="empty-key"),
    ],
)
def test_a_malformed_file_id_or_key_refuses_the_batch_before_any_work(
    runner: BatchRunner, respx_mock: respx.MockRouter, request_: FileRequest
) -> None:
    files = [FileRequest(id=file_id(0)), request_]

    with pytest.raises(InvalidSelectionError) as raised:
        runner.run(files, LANGUAGES)

    assert request_.id not in str(raised.value)
    assert not respx_mock.calls


def test_a_batch_without_an_ocr_language_is_refused(runner: BatchRunner) -> None:
    with pytest.raises(NoLanguageSelectedError, match="No OCR language"):
        runner.run(_requests(1), [])


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (
            lambda drive, extractor: BatchRunner(
                drive, extractor, max_file_bytes=1, max_concurrent_files=0
            ),
            "max_concurrent_files must be at least 1",
        ),
        (
            lambda drive, extractor: BatchRunner(drive, extractor, max_file_bytes=1, max_files=0),
            "max_files must be at least 1",
        ),
    ],
)
def test_limits_that_would_process_nothing_are_refused(
    drive: DriveClient,
    extractor: ExtractionRouter,
    build: Callable[[DriveClient, ExtractionRouter], BatchRunner],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        build(drive, extractor)
