"""What the API receives and sends that is not a service model as it is.

A batch streams one FileResult per status change, then a BatchExport: every file's final
result, which is also the JSON export the user downloads.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from app.config import MAX_FILES_PER_BATCH_CEILING
from app.services.batch.models import FileStatus, FileUpdate
from app.services.batch.progress import BatchProgress
from app.services.extraction.models import ExtractionMethod
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.sniff import FileKind

# Longer than any real Drive folder link, short enough to refuse junk before parsing it.
MAX_URL_LENGTH = 2048
# Drive IDs and resource keys are at most 100 characters; the batch runner checks their shape.
MAX_ID_LENGTH = 200
# All three by default: Tesseract reads a mix of them well, and text read without its
# language comes out as garbage. Arabic first, as Tesseract favours the first language.
DEFAULT_LANGUAGES = (OcrLanguage.ARABIC, OcrLanguage.FRENCH, OcrLanguage.ENGLISH)


class ErrorResponse(BaseModel):
    """Every error answer: a message written for the user."""

    model_config = ConfigDict(frozen=True)

    detail: str


class FolderRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str = Field(
        max_length=MAX_URL_LENGTH, examples=["https://drive.google.com/drive/folders/1AbC"]
    )


class FileSelection(BaseModel):
    """A file picked from a folder listing: its id and resource key, as the listing gave them."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(max_length=MAX_ID_LENGTH)
    resource_key: str | None = Field(default=None, max_length=MAX_ID_LENGTH)


class BatchRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    # The batch runner applies MAX_FILES_PER_BATCH with a clear message; this only bounds
    # the request body.
    files: list[FileSelection] = Field(max_length=MAX_FILES_PER_BATCH_CEILING)
    languages: list[OcrLanguage] = Field(
        default_factory=lambda: list(DEFAULT_LANGUAGES), max_length=len(OcrLanguage)
    )


class PageResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    page: int  # 1-based, as people count pages
    method: ExtractionMethod
    text: str


class FileResult(BaseModel):
    """A file's state: sent on each status change, and kept as it ends in the export."""

    model_config = ConfigDict(frozen=True)

    file_id: str
    status: FileStatus
    name: str | None = None
    # Set when done: the type read from the content, and how its text was read.
    kind: FileKind | None = None
    method: ExtractionMethod | None = None
    text: str | None = None
    pages: list[PageResult] = []
    warnings: list[str] = []
    error: str | None = None  # set when failed

    @classmethod
    def from_update(cls, update: FileUpdate) -> Self:
        result = update.result
        if result is None:
            return cls(
                file_id=update.file_id, status=update.status, name=update.name, error=update.error
            )
        return cls(
            file_id=update.file_id,
            status=update.status,
            name=update.name,
            kind=result.kind,
            method=result.method,
            text=result.text,
            pages=[
                PageResult(page=page.index + 1, method=page.method, text=page.text)
                for page in result.pages
            ],
            warnings=list(result.warnings),
        )


class BatchExport(BaseModel):
    """The whole batch as it ended: the JSON export."""

    model_config = ConfigDict(frozen=True)

    generated_at: datetime
    languages: list[OcrLanguage]
    total: int
    done: int
    failed: int
    files: list[FileResult]  # in the order the files were selected

    @classmethod
    def from_progress(
        cls,
        progress: BatchProgress,
        languages: Sequence[OcrLanguage],
        generated_at: datetime,
    ) -> Self:
        files = progress.files
        return cls(
            generated_at=generated_at,
            languages=list(languages),
            total=len(files),
            done=progress.count(FileStatus.DONE),
            failed=progress.count(FileStatus.FAILED),
            files=[FileResult.from_update(update) for update in files],
        )
