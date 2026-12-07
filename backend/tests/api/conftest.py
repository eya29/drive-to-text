"""An app whose services are fakes or mocked, so API tests need no network and no Tesseract."""

from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import Services, get_services
from app.main import create_app
from app.services.batch.runner import BatchRunner
from app.services.drive.client import DriveClient
from app.services.extraction.readiness import OcrReadinessCheck
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.fakes import FakeExtractor, FakeRunner, FakeSource

API_KEY = "test-api-key"
EXPORT_TIME = datetime(2026, 12, 7, 10, 30, tzinfo=UTC)
MAX_FILE_BYTES = 1000


async def _no_wait(_seconds: float) -> None:
    """Replaces the Drive client's sleep between retries: tests don't wait."""


@pytest.fixture(scope="session")
def http_client() -> httpx.AsyncClient:
    """One client for every API test: building one loads the TLS certificates, about 0.3 s.

    Safe to share: respx answers every request, so it never opens a connection.
    """
    return httpx.AsyncClient()


@pytest.fixture
def tesseract() -> FakeRunner:
    """Stands in for the Tesseract program: answers --list-langs with the three packs."""
    return FakeRunner(stdout=b"List of available languages (3):\nara\neng\nfra\n")


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def extractor() -> FakeExtractor:
    return FakeExtractor()


@pytest.fixture
def services(
    http_client: httpx.AsyncClient,
    tesseract: FakeRunner,
    source: FakeSource,
    extractor: FakeExtractor,
) -> Services:
    # The Drive client is real, its requests mocked with respx. The batch runner reads from
    # fakes, so batch tests choose each file's outcome.
    return Services(
        drive=DriveClient(http_client, API_KEY, sleep=_no_wait),
        ocr_readiness=OcrReadinessCheck(TesseractOcrEngine(run=tesseract)),
        batches=BatchRunner(source, extractor, max_file_bytes=MAX_FILE_BYTES),
        clock=lambda: EXPORT_TIME,
    )


@pytest.fixture
def client(services: Services) -> TestClient:
    # Not entered as a context manager: the startup that builds the real services never runs.
    app = create_app()
    app.dependency_overrides[get_services] = lambda: services
    return TestClient(app)
