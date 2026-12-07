"""Drive client fixtures: a real httpx client mocked by respx, and a sleep that only records."""

from collections.abc import AsyncIterator

import httpx
import pytest

from app.services.drive.client import DriveClient

API_KEY = "test-api-key"
FOLDER_ID = "1FolderIdAbCdEfGhIjKlMnOp"


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


class RecordingSleep:
    """Stands in for asyncio.sleep: records each requested delay and returns at once."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


@pytest.fixture
def sleep() -> RecordingSleep:
    return RecordingSleep()


@pytest.fixture
def drive(http_client: httpx.AsyncClient, sleep: RecordingSleep) -> DriveClient:
    return DriveClient(http_client, API_KEY, sleep=sleep)


def google_error(status: int, reason: str, message: str = "error") -> httpx.Response:
    """A response shaped like the Drive API's error bodies."""
    return httpx.Response(
        status,
        json={"error": {"code": status, "message": message, "errors": [{"reason": reason}]}},
    )
