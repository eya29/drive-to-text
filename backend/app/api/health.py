"""Health endpoints: liveness (the app answers) and readiness (it can read files).

/health only says the process answers: it calls neither Drive nor Tesseract. (The app does
not start at all without valid settings, such as DRIVE_API_KEY.)
/health/ready also checks that Tesseract runs and has every OCR language pack, so a broken
install shows up before a user's files fail because of it. The answer is cached for a while
(see OcrReadinessCheck), so probing it often is cheap. Anyone can call it, so why OCR can't
run goes to the server log, not into the answer.
"""

import logging
from enum import StrEnum
from importlib.metadata import PackageNotFoundError, version
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict

from app.api.dependencies import ServicesDep

router = APIRouter(tags=["health"])

PACKAGE_NAME = "drive-to-text-backend"
# Reported when the app runs from source without being installed, so there is no package
# metadata to read (for example a Docker image built with `uv sync --no-install-project`).
UNKNOWN_VERSION = "unknown"
UNAVAILABLE_MESSAGE = "Text recognition (OCR) can't run on this server. The server log says why."

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["ok"]
    version: str


def installed_version(package_name: str = PACKAGE_NAME) -> str:
    """Return the installed version of the package, or UNKNOWN_VERSION if it isn't installed."""
    try:
        return version(package_name)
    except PackageNotFoundError:
        return UNKNOWN_VERSION


# Read once at import: package metadata does not change while the app runs, and a failed
# lookup must never turn the liveness check into a 500.
APP_VERSION = installed_version()


@router.get("/health")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok", version=APP_VERSION)


class ReadinessStatus(StrEnum):
    READY = "ready"
    UNAVAILABLE = "unavailable"


class ReadinessResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ReadinessStatus
    detail: str | None = None  # set when unavailable


@router.get(
    "/health/ready",
    responses={503: {"model": ReadinessResponse, "description": "OCR can't run"}},
)
async def get_readiness(services: ServicesDep, response: Response) -> ReadinessResponse:
    ocr = await services.ocr_readiness.check()
    if not ocr.is_ready:
        logger.warning("Not ready: %s", ocr.problem)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status=ReadinessStatus.UNAVAILABLE, detail=UNAVAILABLE_MESSAGE)
    return ReadinessResponse(status=ReadinessStatus.READY)
