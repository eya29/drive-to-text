"""End-to-end check against the real Drive API.

Run with:
    DRIVE_API_KEY=... DRIVE_TEST_FOLDER_URL=https://drive.google.com/drive/folders/... \
        uv run pytest -m live

The folder must be shared as "Anyone with the link" and contain at least one PDF or image.
"""

import os
from collections.abc import AsyncIterator

import httpx
import pytest

from app.services.drive.client import DEFAULT_MAX_FILE_SIZE_MB, DriveClient
from app.services.drive.models import BYTES_PER_MB, SupportedMimeType
from app.services.drive.url_parser import parse_folder_url

pytestmark = [
    pytest.mark.live,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not (os.environ.get("DRIVE_API_KEY") and os.environ.get("DRIVE_TEST_FOLDER_URL")),
        reason="set DRIVE_API_KEY and DRIVE_TEST_FOLDER_URL to run live Drive tests",
    ),
]

MAGIC_BYTES = {
    SupportedMimeType.PDF: b"%PDF-",
    SupportedMimeType.PNG: b"\x89PNG\r\n\x1a\n",
    SupportedMimeType.JPEG: b"\xff\xd8\xff",
}


@pytest.fixture
async def drive() -> AsyncIterator[DriveClient]:
    async with httpx.AsyncClient(timeout=30) as http:
        yield DriveClient(http, os.environ["DRIVE_API_KEY"])


async def test_lists_and_downloads_from_real_folder(drive: DriveClient) -> None:
    folder = parse_folder_url(os.environ["DRIVE_TEST_FOLDER_URL"])

    listing = await drive.list_files(folder)

    assert listing.files, "the test folder should contain at least one PDF or image"
    smallest = min(listing.files, key=lambda drive_file: drive_file.size_bytes)
    metadata = await drive.get_file(smallest.id, resource_key=smallest.resource_key)
    content = await drive.download(metadata, max_bytes=DEFAULT_MAX_FILE_SIZE_MB * BYTES_PER_MB)

    assert len(content) == smallest.size_bytes
    assert content.startswith(MAGIC_BYTES[smallest.mime_type])
