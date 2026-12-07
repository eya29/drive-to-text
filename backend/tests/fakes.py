"""Fakes shared by several test modules: they stand in for Tesseract, Drive and extraction."""

import asyncio
import subprocess
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.services.drive.errors import DriveError
from app.services.drive.models import DriveFile, SupportedMimeType
from app.services.extraction.models import ExtractionMethod, ExtractionResult, PageText
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.sniff import FileKind


@dataclass
class FakeRunner:
    """Records each call and answers with a fixed result, or raises a fixed error."""

    stdout: bytes = b""
    stderr: bytes = b""
    returncode: int = 0
    error: Exception | None = None
    calls: list[tuple[list[str], bytes, float]] = field(default_factory=list)

    def __call__(
        self, args: Sequence[str], stdin: bytes, timeout_seconds: float
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((list(args), stdin, timeout_seconds))
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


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
