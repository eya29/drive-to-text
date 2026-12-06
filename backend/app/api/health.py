"""Liveness endpoint used by Docker healthchecks and CI smoke tests."""

from importlib.metadata import version
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(tags=["health"])

PACKAGE_NAME = "drive-to-text-backend"


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


@router.get("/health")
def get_health() -> HealthResponse:
    return HealthResponse(status="ok", version=version(PACKAGE_NAME))
