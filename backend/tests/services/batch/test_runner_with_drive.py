"""BatchRunner with the real Drive client (HTTP mocked) and the real extraction router."""

from collections.abc import AsyncIterator, Sequence

import httpx
import pytest
import respx
from PIL import Image

from app.services.batch.models import FileRequest, FileStatus
from app.services.batch.runner import BatchRunner
from app.services.drive.client import DRIVE_API_URL, DriveClient
from app.services.extraction.errors import UnsupportedFileError
from app.services.extraction.models import ExtractionMethod
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.router import ExtractionRouter
from tests.pdf_factory import make_pdf

pytestmark = pytest.mark.anyio

LANGUAGES = (OcrLanguage.ENGLISH,)
REPORT_ID = "1ReportIdAbCdEfGhIjKlMn"
FAKE_PNG_ID = "1FakePngIdAbCdEfGhIjKlM"
REPORT = make_pdf(["Quarterly report of the company"])


class FakeOcrEngine:
    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> str:
        return "recognised text"


@pytest.fixture
async def http_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


def _serve(
    respx_mock: respx.MockRouter, file_id: str, name: str, mime_type: str, content: bytes
) -> None:
    """Answer Drive's metadata and download requests for one file."""
    url = f"{DRIVE_API_URL}/files/{file_id}"
    # The download route first: the metadata route, with no query filter, would match it too.
    respx_mock.get(url, params={"alt": "media"}).respond(content=content)
    respx_mock.get(url).respond(
        json={"id": file_id, "name": name, "mimeType": mime_type, "size": str(len(content))}
    )


async def test_reads_drive_files_and_reports_each_one(
    respx_mock: respx.MockRouter, http_client: httpx.AsyncClient
) -> None:
    _serve(respx_mock, REPORT_ID, "report.pdf", "application/pdf", REPORT)
    # An AVIF image renamed to .png: Drive calls it a PNG, its content says otherwise.
    avif = b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00"
    _serve(respx_mock, FAKE_PNG_ID, "photo.png", "image/png", avif)
    runner = BatchRunner(
        DriveClient(http_client, "test-api-key"),
        ExtractionRouter(FakeOcrEngine()),
        max_file_bytes=1_000_000,
    )

    files = [FileRequest(id=REPORT_ID), FileRequest(id=FAKE_PNG_ID)]
    final = {
        update.file_id: update
        async for update in runner.run(files, LANGUAGES)
        if update.status.is_final
    }

    report = final[REPORT_ID]
    assert (report.status, report.name) == (FileStatus.DONE, "report.pdf")
    assert report.result is not None
    assert report.result.method is ExtractionMethod.PDF_PARSER
    assert report.result.text == "Quarterly report of the company"
    fake_png = final[FAKE_PNG_ID]
    assert (fake_png.status, fake_png.name) == (FileStatus.FAILED, "photo.png")
    assert fake_png.error == str(UnsupportedFileError())
