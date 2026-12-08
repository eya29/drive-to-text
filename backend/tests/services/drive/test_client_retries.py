"""DriveClient's retries: which errors are retried, the backoff and Retry-After."""

import httpx
import pytest
import respx

from app.services.drive.client import (
    DRIVE_API_URL,
    FOLDER_MIME_TYPE,
    MAX_RETRY_DELAY_SECONDS,
    DriveClient,
)
from app.services.drive.errors import (
    DriveQuotaExceededError,
    DriveRateLimitedError,
    DriveUnavailableError,
    FolderNotAccessibleError,
)
from app.services.drive.url_parser import FolderRef
from tests.services.drive.conftest import API_KEY, FOLDER_ID, RecordingSleep, google_error

pytestmark = pytest.mark.anyio

FOLDER = FolderRef(folder_id=FOLDER_ID)
FOLDER_URL = f"{DRIVE_API_URL}/files/{FOLDER_ID}"
LIST_URL = f"{DRIVE_API_URL}/files"
FOLDER_OK = httpx.Response(200, json={"id": FOLDER_ID, "name": "F", "mimeType": FOLDER_MIME_TYPE})


@pytest.mark.parametrize(
    "transient",
    [
        google_error(429, "rateLimitExceeded"),
        google_error(403, "userRateLimitExceeded"),
        google_error(500, "backendError"),
        google_error(503, "backendError"),
    ],
)
async def test_retries_transient_errors_then_succeeds(
    respx_mock: respx.MockRouter, drive: DriveClient, transient: httpx.Response
) -> None:
    route = respx_mock.get(FOLDER_URL).mock(side_effect=[transient, FOLDER_OK])
    respx_mock.get(LIST_URL).respond(json={"files": []})

    listing = await drive.list_files(FOLDER)

    assert listing.folder.id == FOLDER_ID
    assert route.call_count == 2


async def test_retries_network_failures(respx_mock: respx.MockRouter, drive: DriveClient) -> None:
    route = respx_mock.get(FOLDER_URL).mock(side_effect=[httpx.ReadTimeout("slow"), FOLDER_OK])
    respx_mock.get(LIST_URL).respond(json={"files": []})

    await drive.list_files(FOLDER)

    assert route.call_count == 2


async def test_gives_up_after_max_attempts(
    respx_mock: respx.MockRouter, drive: DriveClient, sleep: RecordingSleep
) -> None:
    route = respx_mock.get(FOLDER_URL).mock(return_value=google_error(429, "rateLimitExceeded"))

    with pytest.raises(DriveRateLimitedError):
        await drive.list_files(FOLDER)

    assert route.call_count == 3
    assert len(sleep.delays) == 2


async def test_keeps_network_cause_when_giving_up(
    respx_mock: respx.MockRouter, drive: DriveClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(side_effect=httpx.ConnectError("down"))

    with pytest.raises(DriveUnavailableError) as raised:
        await drive.list_files(FOLDER)

    assert isinstance(raised.value.__cause__, httpx.ConnectError)


@pytest.mark.parametrize(
    ("response", "expected_error"),
    [
        (google_error(404, "notFound"), FolderNotAccessibleError),
        # A daily quota lasts hours: retrying within seconds only wastes requests.
        (google_error(403, "dailyLimitExceeded"), DriveQuotaExceededError),
    ],
)
async def test_does_not_retry_permanent_errors(
    respx_mock: respx.MockRouter,
    drive: DriveClient,
    sleep: RecordingSleep,
    response: httpx.Response,
    expected_error: type[Exception],
) -> None:
    route = respx_mock.get(FOLDER_URL).mock(return_value=response)

    with pytest.raises(expected_error):
        await drive.list_files(FOLDER)

    assert route.call_count == 1
    assert sleep.delays == []


async def test_backoff_grows_between_attempts(
    respx_mock: respx.MockRouter, http_client: httpx.AsyncClient, sleep: RecordingSleep
) -> None:
    drive = DriveClient(http_client, API_KEY, max_attempts=4, backoff_seconds=1.0, sleep=sleep)
    respx_mock.get(FOLDER_URL).mock(return_value=google_error(503, "backendError"))

    with pytest.raises(DriveUnavailableError):
        await drive.list_files(FOLDER)

    # Base delays 1, 2, 4 seconds, each plus up to 1 second of jitter.
    assert len(sleep.delays) == 3
    for delay, base in zip(sleep.delays, [1.0, 2.0, 4.0], strict=True):
        assert base <= delay <= base + 1.0


async def test_honours_retry_after_with_a_cap(
    respx_mock: respx.MockRouter, drive: DriveClient, sleep: RecordingSleep
) -> None:
    respx_mock.get(FOLDER_URL).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "3"}),
            httpx.Response(429, headers={"Retry-After": "3600"}),
            FOLDER_OK,
        ]
    )
    respx_mock.get(LIST_URL).respond(json={"files": []})

    await drive.list_files(FOLDER)

    assert sleep.delays == [3.0, MAX_RETRY_DELAY_SECONDS]


async def test_rejects_zero_attempts(http_client: httpx.AsyncClient) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        DriveClient(http_client, API_KEY, max_attempts=0)
