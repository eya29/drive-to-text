"""Data returned by the Drive client."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class SupportedMimeType(StrEnum):
    """The only file types the app processes: PDFs go to the PDF parser, images to OCR."""

    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"


class DriveFolder(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str


class DriveFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    mime_type: SupportedMimeType
    size_bytes: int
    # Needed to download files from links shared before 2021; None for most files.
    resource_key: str | None = None


class FolderListing(BaseModel):
    model_config = ConfigDict(frozen=True)

    folder: DriveFolder
    files: list[DriveFile]
    # Files present in the folder but not listed: subfolders, Google Docs, other formats.
    skipped_count: int
