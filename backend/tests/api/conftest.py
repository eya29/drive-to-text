"""The app with its real services. Only Google is replaced: respx answers the Drive API.

Batches run the real extraction (PDFs with a text layer, so no OCR is needed), and the
readiness check runs the real Tesseract.
"""

from datetime import UTC, datetime

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.api.dependencies import Services, get_services
from app.main import create_app
from app.services.batch.runner import BatchRunner
from app.services.drive.client import DriveClient
from app.services.extraction.readiness import OcrReadinessCheck
from app.services.extraction.router import ExtractionRouter
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.drive_files import DriveFiles

API_KEY = "test-api-key"
EXPORT_TIME = datetime(2026, 12, 7, 10, 30, tzinfo=UTC)
MAX_FILE_BYTES = 1_000_000


async def _no_wait(_seconds: float) -> None:
    """Replaces the Drive client's sleep between retries: tests don't wait."""


@pytest.fixture(scope="session")
def http_client() -> httpx.AsyncClient:
    """One client for every API test: building one loads the TLS certificates, about 0.3 s.

    Safe to share: respx answers every request, so it never opens a connection.
    """
    return httpx.AsyncClient()


@pytest.fixture
def drive_files(respx_mock: respx.MockRouter) -> DriveFiles:
    return DriveFiles(respx_mock)


@pytest.fixture
def services(http_client: httpx.AsyncClient) -> Services:
    drive = DriveClient(http_client, API_KEY, sleep=_no_wait)
    ocr = TesseractOcrEngine()
    return Services(
        drive=drive,
        ocr_readiness=OcrReadinessCheck(ocr),
        batches=BatchRunner(drive, ExtractionRouter(ocr), max_file_bytes=MAX_FILE_BYTES),
        clock=lambda: EXPORT_TIME,
    )


@pytest.fixture
def client(services: Services) -> TestClient:
    # Not entered as a context manager: the startup that builds the services from the
    # environment never runs; these are used instead.
    app = create_app()
    app.dependency_overrides[get_services] = lambda: services
    return TestClient(app)
