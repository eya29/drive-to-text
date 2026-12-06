import pytest
from pydantic import ValidationError

from app.config import Settings


def test_reads_values_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "test-key")
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "10")

    settings = Settings(_env_file=None)

    assert settings.drive_api_key.get_secret_value() == "test-key"
    assert settings.max_file_size_bytes == 10 * 1024 * 1024


def test_missing_api_key_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DRIVE_API_KEY", raising=False)

    with pytest.raises(ValidationError, match="drive_api_key"):
        Settings(_env_file=None)


def test_api_key_is_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "super-secret")

    settings = Settings(_env_file=None)

    assert "super-secret" not in repr(settings)
