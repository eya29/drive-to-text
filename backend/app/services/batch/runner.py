"""Run a batch: fetch, download and read several files at once, reporting each file's status.

A file that fails never stops the others: its error becomes its status. Downloads run on the
event loop; reading runs in worker threads, as PDF parsing and OCR are blocking.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable, Sequence
from typing import Protocol

from app.services.batch.errors import (
    EmptyBatchError,
    InvalidSelectionError,
    NoLanguageSelectedError,
    TooManyFilesError,
    UnexpectedFileError,
)
from app.services.batch.models import FileRequest, FileStatus, FileUpdate
from app.services.drive.errors import DriveError, UnexpectedDriveResponseError
from app.services.drive.models import DriveFile
from app.services.drive.url_parser import DRIVE_ID_PATTERN, RESOURCE_KEY_PATTERN
from app.services.extraction.errors import ExtractionError, OcrFailedError
from app.services.extraction.models import ExtractionResult
from app.services.extraction.ocr import OcrLanguage

logger = logging.getLogger(__name__)

# OCR keeps a CPU core busy per file: more files at once only makes each one slower.
MAX_CONCURRENT_FILES = 4
# A batch is shown on one page and returned as one JSON export.
MAX_FILES_PER_BATCH = 100


class FileSource(Protocol):
    """Where files come from: the Drive client in the app, a fake in tests."""

    async def get_file(self, file_id: str, *, resource_key: str | None = None) -> DriveFile: ...

    async def download(self, file: DriveFile, *, max_bytes: int) -> bytes: ...


class TextExtractor(Protocol):
    """Reads a file's text: the extraction router in the app, a fake in tests. Blocking."""

    def extract(self, content: bytes, languages: Sequence[OcrLanguage]) -> ExtractionResult: ...


class BatchRunner:
    """Runs batches of files. One runner serves the whole app: `max_concurrent_files` is a
    limit for the server, shared by every batch running at the same time.
    """

    def __init__(
        self,
        source: FileSource,
        extractor: TextExtractor,
        *,
        max_file_bytes: int,
        max_concurrent_files: int = MAX_CONCURRENT_FILES,
        max_files: int = MAX_FILES_PER_BATCH,
    ) -> None:
        if max_concurrent_files < 1:
            raise ValueError("max_concurrent_files must be at least 1")
        if max_files < 1:
            raise ValueError("max_files must be at least 1")
        self._source = source
        self._extractor = extractor
        self._max_file_bytes = max_file_bytes
        self._max_files = max_files
        self._max_concurrent_files = max_concurrent_files
        # Shared by every batch, so that several users at once can't start more files than
        # the server has cores for.
        self._slots = asyncio.Semaphore(max_concurrent_files)

    def run(
        self, files: Sequence[FileRequest], languages: Sequence[OcrLanguage]
    ) -> AsyncGenerator[FileUpdate]:
        """Start processing `files` and return their status updates as they happen.

        First comes a PENDING update for every file, in the order given, then PROCESSING,
        DONE or FAILED updates in the order they happen. Each file ends with exactly one DONE
        or FAILED update. A file selected twice is processed once.

        Raises EmptyBatchError, InvalidSelectionError, TooManyFilesError or
        NoLanguageSelectedError here, before any file is touched. Closing the iterator early
        stops the files still in progress.
        """
        # IDs come from the browser: checked before they reach a log line or an update.
        if not all(_is_valid_request(file) for file in files):
            raise InvalidSelectionError()
        unique_files = list({file.id: file for file in files}.values())
        if not unique_files:
            raise EmptyBatchError()
        if len(unique_files) > self._max_files:
            raise TooManyFilesError(self._max_files, len(unique_files))
        if not languages:
            raise NoLanguageSelectedError()
        return self._updates(unique_files, tuple(languages))

    async def _updates(
        self, files: list[FileRequest], languages: tuple[OcrLanguage, ...]
    ) -> AsyncGenerator[FileUpdate]:
        for file in files:
            yield FileUpdate(file_id=file.id, status=FileStatus.PENDING)

        updates: asyncio.Queue[FileUpdate] = asyncio.Queue()
        # Lets only a few of this batch's files wait for a shared slot. The shared queue is
        # first come, first served: without this gate, a 100-file batch would queue all its
        # files at once and a second user's batch would wait for every one of them.
        batch_slots = asyncio.Semaphore(self._max_concurrent_files)
        tasks = [
            asyncio.create_task(self._process(file, languages, batch_slots, updates.put_nowait))
            for file in files
        ]
        try:
            unfinished = len(files)
            while unfinished:
                update = await updates.get()
                if update.status.is_final:
                    unfinished -= 1
                yield update
        finally:
            # Reached early when the caller stops listening (the browser tab was closed).
            # A file already in a worker thread runs on to its own time limit and keeps its
            # slot until then, but its result is dropped and no new file of this batch starts.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _process(
        self,
        request: FileRequest,
        languages: tuple[OcrLanguage, ...],
        batch_slots: asyncio.Semaphore,
        emit: Callable[[FileUpdate], None],
    ) -> None:
        """Process one file and emit its updates. Never raises: failures become FAILED."""
        name: str | None = None
        try:
            async with batch_slots:
                await self._slots.acquire()
                try:
                    emit(FileUpdate(file_id=request.id, status=FileStatus.PROCESSING))
                    # The type and size come from Drive, never from what the browser sent.
                    drive_file = await self._source.get_file(
                        request.id, resource_key=request.resource_key
                    )
                    name = drive_file.name
                    content = await self._source.download(
                        drive_file, max_bytes=self._max_file_bytes
                    )
                except BaseException:
                    self._slots.release()
                    raise
                result = await self._extract_in_thread(content, languages)
        except (DriveError, ExtractionError) as error:
            _log_failure(request.id, error)
            emit(_failed(request.id, name, str(error)))
        except Exception:
            logger.exception("Unexpected error while processing file %s", request.id)
            emit(_failed(request.id, name, str(UnexpectedFileError())))
        else:
            emit(FileUpdate(file_id=request.id, status=FileStatus.DONE, name=name, result=result))

    async def _extract_in_thread(
        self, content: bytes, languages: tuple[OcrLanguage, ...]
    ) -> ExtractionResult:
        """Read the file in a worker thread, and free the caller's slot when the thread ends.

        A thread can't be stopped: when a batch is closed, the file's task is cancelled but its
        thread runs on. Its slot stays taken until then, so new files never pile up on top of
        threads that are still working.
        """
        work = asyncio.ensure_future(asyncio.to_thread(self._extractor.extract, content, languages))
        work.add_done_callback(self._free_slot)
        return await asyncio.shield(work)

    def _free_slot(self, work: asyncio.Future[ExtractionResult]) -> None:
        self._slots.release()
        # A batch closed before its thread ended never reads the outcome: mark a late error as
        # seen, so it is dropped with the result instead of logged as never retrieved.
        if not work.cancelled():
            work.exception()


def _is_valid_request(request: FileRequest) -> bool:
    if not DRIVE_ID_PATTERN.fullmatch(request.id):
        return False
    return request.resource_key is None or bool(
        RESOURCE_KEY_PATTERN.fullmatch(request.resource_key)
    )


def _failed(file_id: str, name: str | None, error: str) -> FileUpdate:
    return FileUpdate(file_id=file_id, status=FileStatus.FAILED, name=name, error=error)


def _log_failure(file_id: str, error: DriveError | ExtractionError) -> None:
    # The user sees the message; the logs also get what only an operator can act on: Tesseract's
    # own output, or how Google's answer was unexpected.
    if isinstance(error, OcrFailedError | UnexpectedDriveResponseError):
        detail = f" ({error.detail})"
    else:
        detail = ""
    logger.info("File %s failed: %s%s", file_id, type(error).__name__, detail)
