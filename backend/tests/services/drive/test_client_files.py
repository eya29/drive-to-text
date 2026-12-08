"""DriveClient.get_file and download: metadata, refusals and the size limit."""

from collections.abc import Awaitable, Callable

import httpx
import pytest
import respx

from app.services.drive.client import DRIVE_API_URL, DriveClient
from app.services.drive.errors import (
    DriveAccessDeniedError,
    DriveQuotaExceededError,
    FileNotAccessibleError,
    FileTooLargeError,
    InvalidFileIdError,
    InvalidResourceKeyError,
    UnsupportedFileTypeError,
)
from app.services.drive.models import DriveFile, SupportedMimeType
from tests.services.drive.conftest import API_KEY, google_error

pytestmark = pytest.mark.anyio

FILE_ID = "1FileIdAbCdEfGhIjKlMnOpQr"
FILE_URL = f"{DRIVE_API_URL}/files/{FILE_ID}"
PDF_FILE = DriveFile(id=FILE_ID, name="report.pdf", mime_type=SupportedMimeType.PDF, size_bytes=11)


# --- get_file ---------------------------------------------------------------


async def test_get_file_returns_metadata(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    respx_mock.get(FILE_URL).respond(
        json={"id": FILE_ID, "name": "scan.jpg", "mimeType": "image/jpeg", "size": "4096"}
    )

    drive_file = await drive.get_file(FILE_ID)

    assert drive_file == DriveFile(
        id=FILE_ID, name="scan.jpg", mime_type=SupportedMimeType.JPEG, size_bytes=4096
    )


async def test_get_file_rejects_unsupported_types(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FILE_URL).respond(
        json={"id": FILE_ID, "name": "notes", "mimeType": "application/vnd.google-apps.document"}
    )

    with pytest.raises(UnsupportedFileTypeError, match="'notes'"):
        await drive.get_file(FILE_ID)


async def test_get_file_reports_private_file(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FILE_URL).mock(return_value=google_error(404, "notFound"))

    with pytest.raises(FileNotAccessibleError):
        await drive.get_file(FILE_ID)


async def test_get_file_reports_file_in_the_trash(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FILE_URL).respond(
        json={
            "id": FILE_ID,
            "name": "old.pdf",
            "mimeType": "application/pdf",
            "size": "10",
            "trashed": True,
        }
    )

    with pytest.raises(FileNotAccessibleError, match="in the trash"):
        await drive.get_file(FILE_ID)


@pytest.mark.parametrize("bad_id", ["../about", "abc", "1FileId/../../x", "id with spaces12"])
async def test_get_file_rejects_malformed_ids_without_calling_drive(
    respx_mock: respx.MockRouter, drive: DriveClient, bad_id: str
) -> None:
    with pytest.raises(InvalidFileIdError):
        await drive.get_file(bad_id)

    assert not respx_mock.calls


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda drive, key: drive.get_file(FILE_ID, resource_key=key), id="get-file"),
        pytest.param(
            lambda drive, key: drive.download(
                PDF_FILE.model_copy(update={"resource_key": key}), max_bytes=100
            ),
            id="download",
        ),
    ],
)
async def test_a_malformed_resource_key_is_refused_without_calling_drive(
    respx_mock: respx.MockRouter,
    drive: DriveClient,
    call: Callable[[DriveClient, str], Awaitable[object]],
) -> None:
    with pytest.raises(InvalidResourceKeyError):
        await call(drive, "0-abc,1Other/0-xyz")

    assert not respx_mock.calls


# --- download ---------------------------------------------------------------


async def test_download_returns_content(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    route = respx_mock.get(FILE_URL, params={"alt": "media"}).respond(content=b"%PDF-1.7 abc")

    content = await drive.download(PDF_FILE, max_bytes=1024)

    assert content == b"%PDF-1.7 abc"
    assert route.calls.last.request.headers["X-Goog-Api-Key"] == API_KEY


async def test_download_refuses_large_file_before_requesting_it(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    big_file = PDF_FILE.model_copy(update={"size_bytes": 30_000_000})

    with pytest.raises(FileTooLargeError, match=r"30\.0 MB, above the 25\.0 MB limit"):
        await drive.download(big_file, max_bytes=25_000_000)

    assert not respx_mock.calls


def test_too_large_message_uses_the_megabytes_the_page_shows() -> None:
    # The page lists 26,500,000 bytes as 26.5 MB: the refusal must say the same.
    error = FileTooLargeError(max_bytes=25_000_000, size_bytes=26_500_000)

    assert str(error) == "This file is 26.5 MB, above the 25.0 MB limit."


async def test_download_stops_when_content_exceeds_limit(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    # Metadata claims 11 bytes, but Drive sends more: the byte count is what counts.
    respx_mock.get(FILE_URL, params={"alt": "media"}).respond(content=b"x" * 5000)

    with pytest.raises(FileTooLargeError, match="larger than"):
        await drive.download(PDF_FILE, max_bytes=100)


async def test_download_sends_resource_key(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    route = respx_mock.get(FILE_URL, params={"alt": "media"}).respond(content=b"data")

    await drive.download(PDF_FILE.model_copy(update={"resource_key": "0-rk"}), max_bytes=100)

    assert route.calls.last.request.headers["X-Goog-Drive-Resource-Keys"] == f"{FILE_ID}/0-rk"


@pytest.mark.parametrize(
    ("response", "expected_error"),
    [
        (google_error(404, "notFound"), FileNotAccessibleError),
        (google_error(403, "cannotDownloadAbusiveFile"), DriveAccessDeniedError),
        (google_error(403, "downloadQuotaExceeded"), DriveQuotaExceededError),
    ],
)
async def test_download_maps_errors(
    respx_mock: respx.MockRouter,
    drive: DriveClient,
    response: httpx.Response,
    expected_error: type[Exception],
) -> None:
    respx_mock.get(FILE_URL, params={"alt": "media"}).mock(return_value=response)

    with pytest.raises(expected_error):
        await drive.download(PDF_FILE, max_bytes=100)


async def test_download_retries_dropped_connections(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    route = respx_mock.get(FILE_URL, params={"alt": "media"}).mock(
        side_effect=[
            httpx.RemoteProtocolError("connection reset"),
            httpx.Response(200, content=b"ok"),
        ]
    )

    content = await drive.download(PDF_FILE, max_bytes=100)

    assert content == b"ok"
    assert route.call_count == 2
