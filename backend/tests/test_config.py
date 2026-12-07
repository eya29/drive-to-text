"""Settings read from the environment: defaults, the hidden API key, and the limits' bounds."""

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


def test_batch_limits_have_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "test-key")

    settings = Settings(_env_file=None)

    assert settings.max_files_per_batch == 100
    assert settings.max_concurrent_files == 4
    assert settings.max_seconds_per_pdf == 120
    assert settings.max_pdf_pages == 500


def test_ocr_settings_have_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "test-key")

    settings = Settings(_env_file=None)

    assert settings.ocr_dpi == 300
    assert settings.max_ocr_pages == 30
    assert settings.ocr_timeout_seconds == 60


@pytest.mark.parametrize(
    "variable",
    [
        "MAX_FILES_PER_BATCH",
        "MAX_CONCURRENT_FILES",
        "MAX_SECONDS_PER_PDF",
        "MAX_PDF_PAGES",
        "OCR_DPI",
        "MAX_OCR_PAGES",
        "OCR_TIMEOUT_SECONDS",
    ],
)
def test_limits_must_be_positive(monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "test-key")
    monkeypatch.setenv(variable, "0")

    with pytest.raises(ValidationError, match=variable.lower()):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("variable", "too_high"), [("MAX_FILES_PER_BATCH", 1001), ("OCR_DPI", 601)]
)
def test_limits_have_a_ceiling(
    monkeypatch: pytest.MonkeyPatch, variable: str, too_high: int
) -> None:
    monkeypatch.setenv("DRIVE_API_KEY", "test-key")
    monkeypatch.setenv(variable, str(too_high))

    with pytest.raises(ValidationError, match=variable.lower()):
        Settings(_env_file=None)
