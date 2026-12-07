"""Health endpoints: liveness (the app answers) and readiness (it can read files).

/health is for Docker healthchecks and CI smoke tests: it never depends on anything else.
/health/ready also checks that Tesseract runs and has every OCR language pack, so a broken
install shows up before a user's files fail because of it. The answer is cached for a while
(see OcrReadinessCheck), so probing it often is cheap.
"""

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


class ReadinessResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["ready", "unavailable"]
    detail: str | None = None  # why it is unavailable, for the operator


@router.get(
    "/health/ready",
    responses={503: {"model": ReadinessResponse, "description": "OCR can't run"}},
)
async def get_readiness(services: ServicesDep, response: Response) -> ReadinessResponse:
    ocr = await services.ocr_readiness.check()
    if not ocr.is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable", detail=ocr.problem)
    return ReadinessResponse(status="ready")
