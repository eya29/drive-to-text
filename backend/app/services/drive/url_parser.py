"""Turn a pasted Google Drive link into a folder ID, without any network call."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from app.services.drive.errors import (
    EmptyDriveUrlError,
    GoogleDocsLinkError,
    InvalidFolderIdError,
    InvalidResourceKeyError,
    NoFolderInLinkError,
    NotADriveLinkError,
    NotAFolderError,
)

DRIVE_HOST = "drive.google.com"
# Google Docs, Sheets and Slides files live here: a common wrong paste, worth its own message.
DOCS_HOST = "docs.google.com"
# Drive IDs are URL-safe base64-like strings. Validating them here also guarantees that an ID
# can be put inside a Drive API query without escaping.
DRIVE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{10,100}$")
# Resource keys use the same characters. They go into a header that lists "id/key" pairs
# separated by commas, so a "/", a "," or a line break would change what the header says.
RESOURCE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


@dataclass(frozen=True)
class FolderRef:
    folder_id: str
    # Links shared before Google's 2021 security update carry a resource key that must be sent
    # back with every request, otherwise the API answers 404.
    resource_key: str | None = None


def parse_folder_url(raw_url: str) -> FolderRef:
    """Extract the folder ID (and resource key, if any) from a Drive folder link.

    Accepted shapes:
      https://drive.google.com/drive/folders/<id>
      https://drive.google.com/drive/u/<n>/folders/<id>
      https://drive.google.com/open?id=<id>
    with or without the scheme, query parameters such as ?usp=sharing, and a resourcekey.
    """
    text = raw_url.strip()
    if not text:
        raise EmptyDriveUrlError()
    if "://" not in text:
        text = f"https://{text}"

    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if host == DOCS_HOST:
        raise GoogleDocsLinkError()
    if parts.scheme not in {"http", "https"} or host != DRIVE_HOST:
        raise NotADriveLinkError()

    segments = [segment for segment in parts.path.split("/") if segment]
    query = parse_qs(parts.query)

    if "file" in segments:
        raise NotAFolderError()

    folder_id = _folder_id_from_path(segments) or _first(query.get("id"))
    if folder_id is None:
        raise NoFolderInLinkError()
    if not DRIVE_ID_PATTERN.fullmatch(folder_id):
        raise InvalidFolderIdError()

    resource_key = _first(query.get("resourcekey"))
    check_resource_key(resource_key)
    return FolderRef(folder_id=folder_id, resource_key=resource_key)


def check_resource_key(resource_key: str | None) -> None:
    """Refuse a resource key that could change the request header it is sent in."""
    if resource_key is not None and not RESOURCE_KEY_PATTERN.fullmatch(resource_key):
        raise InvalidResourceKeyError()


def _folder_id_from_path(segments: list[str]) -> str | None:
    if "folders" not in segments:
        return None
    index = segments.index("folders")
    return segments[index + 1] if index + 1 < len(segments) else None


def _first(values: list[str] | None) -> str | None:
    return values[0] if values else None
