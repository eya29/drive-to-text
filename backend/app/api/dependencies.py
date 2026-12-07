"""The services the routes use, built once per app from the settings, and how routes get them.

One instance of each service serves every request: the HTTP client pools its connections,
and the batch runner's limit on files processed at once applies to the whole server.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, cast

import httpx
from fastapi import Depends, Request

from app.config import Settings
from app.services.batch.runner import BatchRunner
from app.services.drive.client import DriveClient
from app.services.extraction.readiness import CHECK_TIMEOUT_SECONDS, OcrReadinessCheck
from app.services.extraction.router import ExtractionRouter
from app.services.extraction.tesseract import TesseractOcrEngine


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Services:
    drive: DriveClient
    ocr_readiness: OcrReadinessCheck
    batches: BatchRunner
    clock: Callable[[], datetime] = utc_now  # dates the export; tests fix it


def build_services(settings: Settings, http: httpx.AsyncClient) -> Services:
    """Wire the services together, each limit taken from the settings."""
    drive = DriveClient(http, settings.drive_api_key.get_secret_value())
    ocr = TesseractOcrEngine(timeout_seconds=settings.ocr_timeout_seconds)
    router = ExtractionRouter(
        ocr,
        ocr_dpi=settings.ocr_dpi,
        max_ocr_pages=settings.max_ocr_pages,
        max_pdf_pages=settings.max_pdf_pages,
        time_limit_seconds=settings.max_seconds_per_pdf,
    )
    batches = BatchRunner(
        drive,
        router,
        max_file_bytes=settings.max_file_size_bytes,
        max_concurrent_files=settings.max_concurrent_files,
        max_files=settings.max_files_per_batch,
    )
    # Its own engine, with a short timeout: a check must not hold a worker thread for as
    # long as reading an image may.
    readiness = OcrReadinessCheck(TesseractOcrEngine(timeout_seconds=CHECK_TIMEOUT_SECONDS))
    return Services(drive=drive, ocr_readiness=readiness, batches=batches)


def get_services(request: Request) -> Services:
    """The services built at startup (see app.main). Tests override this dependency."""
    return cast(Services, request.app.state.services)


ServicesDep = Annotated[Services, Depends(get_services)]
