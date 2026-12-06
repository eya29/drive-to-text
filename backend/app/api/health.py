"""Liveness endpoint used by Docker healthchecks and CI smoke tests."""

from importlib.metadata import PackageNotFoundError, version
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["health"])

PACKAGE_NAME = "drive-to-text-backend"
# Reported when the app runs from source without being installed, so there is no package
# metadata to read (for example a Docker image built with `uv sync --no-install-project`).
UNKNOWN_VERSION = "unknown"


class HealthResponse(BaseModel):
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
