"""Turn a pasted Google Drive link into a folder ID, without any network call."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from app.services.drive.errors import InvalidDriveUrlError, InvalidFolderIdError

DRIVE_HOST = "drive.google.com"
# Google Docs, Sheets and Slides files live here: a common wrong paste, worth its own message.
DOCS_HOST = "docs.google.com"
# Drive IDs are URL-safe base64-like strings. Validating them here also guarantees that an ID
# can be put inside a Drive API query without escaping.
DRIVE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{10,100}$")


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
        raise InvalidDriveUrlError("Paste the link of a public Google Drive folder.")
    if "://" not in text:
        text = f"https://{text}"

    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if host == DOCS_HOST:
        raise InvalidDriveUrlError(
            "This link points to a Google Docs, Sheets or Slides file, not a folder. "
            "Paste the link of the folder that contains it."
        )
    if parts.scheme not in {"http", "https"} or host != DRIVE_HOST:
        raise InvalidDriveUrlError(
            "This is not a Google Drive folder link. It should start with "
            "https://drive.google.com/drive/folders/."
        )

    segments = [segment for segment in parts.path.split("/") if segment]
    query = parse_qs(parts.query)

    if "file" in segments:
        raise InvalidDriveUrlError(
            "This link points to a file, not a folder. "
            "Paste the link of the folder that contains it."
        )

    folder_id = _folder_id_from_path(segments) or _first(query.get("id"))
    if folder_id is None:
        raise InvalidDriveUrlError(
            "No folder found in this link. Open the folder in Google Drive and copy its link."
        )
    if not DRIVE_ID_PATTERN.fullmatch(folder_id):
        raise InvalidFolderIdError()

    return FolderRef(folder_id=folder_id, resource_key=_first(query.get("resourcekey")))


def _folder_id_from_path(segments: list[str]) -> str | None:
    if "folders" not in segments:
        return None
    index = segments.index("folders")
    return segments[index + 1] if index + 1 < len(segments) else None


def _first(values: list[str] | None) -> str | None:
    return values[0] if values else None
