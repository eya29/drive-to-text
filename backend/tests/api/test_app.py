"""The app builds its services once at startup, from the settings it is given."""

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import Services, build_services
from app.config import Settings
from app.main import create_app
from app.services.batch.errors import TooManyFilesError
from app.services.batch.models import FileRequest
from app.services.extraction.ocr import OcrLanguage


def _settings(**overrides: int) -> Settings:
    settings = Settings(_env_file=None, drive_api_key=SecretStr("test-key"))
    return settings.model_copy(update=overrides)


def test_startup_builds_the_services_from_the_given_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DRIVE_API_KEY", raising=False)  # the given settings are enough

    with TestClient(create_app(_settings())) as client:
        services = client.app.state.services  # type: ignore[attr-defined]

    assert isinstance(services, Services)


@pytest.mark.anyio
async def test_the_batch_limits_come_from_the_settings() -> None:
    async with httpx.AsyncClient() as http:
        services = build_services(_settings(max_files_per_batch=2), http)

    files = [FileRequest(id=f"1FileId{number:04d}AbCdEfGhIjKl") for number in range(3)]
    with pytest.raises(TooManyFilesError, match="at most 2"):
        services.batches.run(files, [OcrLanguage.ENGLISH])
