"""What the API receives and sends that is not a service model as it is.

A batch streams one FileResult per status change, then a BatchExport: every file's final
result, which is also the JSON export the user downloads.
"""

from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from app.config import MAX_FILES_PER_BATCH_CEILING
from app.services.batch.models import FileStatus, FileUpdate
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


class BatchExportBuilder:
    """Keeps each file's latest state, in the order the files were selected."""

    def __init__(self, languages: list[OcrLanguage]) -> None:
        self._languages = languages
        # Every file's first update is PENDING, sent in selection order; later updates
        # replace its value and keep its place.
        self._files: dict[str, FileResult] = {}

    def record(self, result: FileResult) -> None:
        self._files[result.file_id] = result

    def build(self, generated_at: datetime) -> BatchExport:
        files = list(self._files.values())
        return BatchExport(
            generated_at=generated_at,
            languages=self._languages,
            total=len(files),
            done=sum(file.status is FileStatus.DONE for file in files),
            failed=sum(file.status is FileStatus.FAILED for file in files),
            files=files,
        )
