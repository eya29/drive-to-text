"""DriveClient.list_folder: which files are kept, pagination, and what the query asks Google for."""

import httpx
import pytest
import respx

from app.services.drive.client import DRIVE_API_URL, FOLDER_MIME_TYPE, DriveClient
from app.services.drive.errors import (
    DriveAccessDeniedError,
    DriveConfigurationError,
    DriveQuotaExceededError,
    DriveRateLimitedError,
    DriveUnavailableError,
    FolderNotAccessibleError,
    InvalidFolderIdError,
    InvalidResourceKeyError,
    NotAFolderError,
    UnexpectedDriveResponseError,
)
from app.services.drive.models import SupportedMimeType
from app.services.drive.url_parser import FolderRef
from tests.services.drive.conftest import API_KEY, FOLDER_ID, google_error

pytestmark = pytest.mark.anyio

FOLDER = FolderRef(folder_id=FOLDER_ID)
FOLDER_URL = f"{DRIVE_API_URL}/files/{FOLDER_ID}"
LIST_URL = f"{DRIVE_API_URL}/files"
FOLDER_METADATA = {"id": FOLDER_ID, "name": "Invoices", "mimeType": FOLDER_MIME_TYPE}


def mock_folder(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(FOLDER_URL).respond(json=FOLDER_METADATA)


async def test_keeps_only_pdfs_and_images(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(
        json={
            "files": [
                {"id": "f1", "name": "report.pdf", "mimeType": "application/pdf", "size": "2048"},
                {"id": "f2", "name": "scan.png", "mimeType": "image/png", "size": "100"},
                {"id": "f3", "name": "photo.jpg", "mimeType": "image/jpeg", "size": "300"},
                {"id": "f4", "name": "sub", "mimeType": FOLDER_MIME_TYPE},
                {"id": "f5", "name": "notes", "mimeType": "application/vnd.google-apps.document"},
                {"id": "f6", "name": "link", "mimeType": "application/vnd.google-apps.shortcut"},
                {"id": "f7", "name": "anim.gif", "mimeType": "image/gif", "size": "10"},
                {"id": "f8", "name": "data.csv", "mimeType": "text/csv", "size": "10"},
            ]
        }
    )

    listing = await drive.list_files(FOLDER)

    assert listing.folder.name == "Invoices"
    assert [(f.id, f.mime_type, f.size_bytes) for f in listing.files] == [
        ("f1", SupportedMimeType.PDF, 2048),
        ("f2", SupportedMimeType.PNG, 100),
        ("f3", SupportedMimeType.JPEG, 300),
    ]
    assert listing.skipped_count == 5


async def test_lists_name_type_and_size_of_jpg_and_jpeg_files(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    # Drive reports both .jpg and .jpeg files as image/jpeg.
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(
        json={
            "files": [
                {"id": "a", "name": "photo.jpg", "mimeType": "image/jpeg", "size": "10"},
                {"id": "b", "name": "PHOTO.JPEG", "mimeType": "image/jpeg", "size": "20"},
            ]
        }
    )

    listing = await drive.list_files(FOLDER)

    assert [(f.name, f.mime_type, f.size_bytes) for f in listing.files] == [
        ("photo.jpg", SupportedMimeType.JPEG, 10),
        ("PHOTO.JPEG", SupportedMimeType.JPEG, 20),
    ]


@pytest.mark.parametrize(
    ("name", "mime_type"),
    [
        ("image.webp", "image/webp"),
        ("image.heic", "image/heic"),
        ("image.tiff", "image/tiff"),
        ("image.bmp", "image/bmp"),
        ("image.svg", "image/svg+xml"),
        ("anim.gif", "image/gif"),
        ("letter.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("drawing", "application/vnd.google-apps.drawing"),
        ("clip.mp4", "video/mp4"),
        ("notes.txt", "text/plain"),
        # The name is not trusted: only the type Drive detected counts.
        ("fake.pdf", "application/octet-stream"),
    ],
)
async def test_skips_everything_but_pdf_png_and_jpeg(
    respx_mock: respx.MockRouter, drive: DriveClient, name: str, mime_type: str
) -> None:
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(
        json={"files": [{"id": "x", "name": name, "mimeType": mime_type, "size": "10"}]}
    )

    listing = await drive.list_files(FOLDER)

    assert listing.files == []
    assert listing.skipped_count == 1


async def test_skips_supported_file_without_size(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    # Size is shown to the user and checked against the limit, so a file without one is skipped.
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(
        json={"files": [{"id": "x", "name": "a.pdf", "mimeType": "application/pdf"}]}
    )

    listing = await drive.list_files(FOLDER)

    assert listing.files == []
    assert listing.skipped_count == 1


async def test_empty_folder_returns_no_files(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(json={"files": []})

    listing = await drive.list_files(FOLDER)

    assert listing.files == []
    assert listing.skipped_count == 0


async def test_follows_pagination(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    mock_folder(respx_mock)
    pdf = {"mimeType": "application/pdf", "size": "1"}
    respx_mock.get(LIST_URL, params={"pageToken": "page-2"}).respond(
        json={"files": [{"id": "b", "name": "b.pdf", **pdf}]}
    )
    respx_mock.get(LIST_URL).respond(
        json={"files": [{"id": "a", "name": "a.pdf", **pdf}], "nextPageToken": "page-2"}
    )

    listing = await drive.list_files(FOLDER)

    assert [f.id for f in listing.files] == ["a", "b"]


async def test_lists_direct_children_only_and_ignores_trash(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    mock_folder(respx_mock)
    route = respx_mock.get(LIST_URL).respond(json={"files": []})

    await drive.list_files(FOLDER)

    query = route.calls.last.request.url.params["q"]
    assert query == f"'{FOLDER_ID}' in parents and trashed = false"


async def test_sends_api_key_in_header_not_in_url(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    folder_route = respx_mock.get(FOLDER_URL).respond(json=FOLDER_METADATA)
    list_route = respx_mock.get(LIST_URL).respond(json={"files": []})

    await drive.list_files(FOLDER)

    for route in (folder_route, list_route):
        request = route.calls.last.request
        assert request.headers["X-Goog-Api-Key"] == API_KEY
        assert API_KEY not in str(request.url)


async def test_sends_resource_key_for_old_shared_links(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    folder_route = respx_mock.get(FOLDER_URL).respond(json=FOLDER_METADATA)
    list_route = respx_mock.get(LIST_URL).respond(json={"files": []})

    await drive.list_files(FolderRef(folder_id=FOLDER_ID, resource_key="0-key"))

    for route in (folder_route, list_route):
        header = route.calls.last.request.headers["X-Goog-Drive-Resource-Keys"]
        assert header == f"{FOLDER_ID}/0-key"


async def test_missing_folder_asks_to_check_the_link(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(return_value=google_error(404, "notFound"))

    with pytest.raises(FolderNotAccessibleError, match=r"doesn't exist.*Check the link"):
        await drive.list_files(FOLDER)


async def test_folder_in_the_trash_is_reported_as_missing(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FOLDER_URL).respond(json={**FOLDER_METADATA, "trashed": True})
    list_route = respx_mock.get(LIST_URL).respond(json={"files": []})

    with pytest.raises(FolderNotAccessibleError):
        await drive.list_files(FOLDER)

    assert not list_route.called


@pytest.mark.parametrize("bad_id", ["../about", "abc", "x' in parents or 'y12345"])
async def test_rejects_malformed_folder_ids_without_calling_drive(
    respx_mock: respx.MockRouter, drive: DriveClient, bad_id: str
) -> None:
    with pytest.raises(InvalidFolderIdError):
        await drive.list_files(FolderRef(folder_id=bad_id))

    assert not respx_mock.calls


async def test_rejects_a_malformed_resource_key_without_calling_drive(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    with pytest.raises(InvalidResourceKeyError):
        await drive.list_files(FolderRef(folder_id=FOLDER_ID, resource_key="0-abc/x"))

    assert not respx_mock.calls


async def test_link_to_a_file_is_rejected(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    respx_mock.get(FOLDER_URL).respond(
        json={"id": FOLDER_ID, "name": "a.pdf", "mimeType": "application/pdf", "size": "1"}
    )

    with pytest.raises(NotAFolderError, match="file, not a folder"):
        await drive.list_files(FOLDER)


@pytest.mark.parametrize(
    ("response", "expected_error"),
    [
        (google_error(404, "notFound"), FolderNotAccessibleError),
        (
            google_error(400, "badRequest", "API key not valid. Please pass a valid API key."),
            DriveConfigurationError,
        ),
        (google_error(400, "keyInvalid"), DriveConfigurationError),
        (google_error(403, "accessNotConfigured"), DriveConfigurationError),
        (
            httpx.Response(
                403,
                json={
                    "error": {
                        "code": 403,
                        "message": "blocked",
                        "details": [{"reason": "API_KEY_SERVICE_BLOCKED"}],
                    }
                },
            ),
            DriveConfigurationError,
        ),
        (google_error(403, "dailyLimitExceeded"), DriveQuotaExceededError),
        (google_error(403, "userRateLimitExceeded"), DriveRateLimitedError),
        (google_error(429, "rateLimitExceeded"), DriveRateLimitedError),
        (google_error(403, "forbidden"), DriveAccessDeniedError),
        (google_error(500, "backendError"), DriveUnavailableError),
        (httpx.Response(503, text="<html>Service Unavailable</html>"), DriveUnavailableError),
        (httpx.Response(500, json={"error": "backend down"}), DriveUnavailableError),
        (httpx.Response(500, json=["not", "an", "object"]), DriveUnavailableError),
        (httpx.Response(418, text="teapot"), UnexpectedDriveResponseError),
    ],
)
async def test_maps_api_errors_to_typed_errors(
    respx_mock: respx.MockRouter,
    drive: DriveClient,
    response: httpx.Response,
    expected_error: type[Exception],
) -> None:
    respx_mock.get(FOLDER_URL).mock(return_value=response)

    with pytest.raises(expected_error):
        await drive.list_files(FOLDER)


async def test_network_failure_is_reported_as_unavailable(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(side_effect=httpx.ConnectError("no route to host"))

    with pytest.raises(DriveUnavailableError):
        await drive.list_files(FOLDER)


async def test_malformed_body_is_reported_clearly(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FOLDER_URL).respond(text="not json")

    with pytest.raises(UnexpectedDriveResponseError):
        await drive.list_files(FOLDER)


async def test_endless_pagination_is_stopped(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    mock_folder(respx_mock)
    respx_mock.get(LIST_URL).respond(json={"files": [], "nextPageToken": "again"})

    with pytest.raises(UnexpectedDriveResponseError) as raised:
        await drive.list_files(FOLDER)
    assert raised.value.detail == "folder listing did not end"
