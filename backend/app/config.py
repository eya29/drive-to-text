"""Application settings, read from environment variables or a local .env file.

Every setting is documented in .env.example at the repository root.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.services.batch.runner import MAX_CONCURRENT_FILES, MAX_FILES_PER_BATCH
from app.services.extraction.router import (
    MAX_OCR_PAGES,
    MAX_PDF_PAGES,
    MAX_SECONDS_PER_PDF,
    OCR_DPI,
)
from app.services.extraction.tesseract import DEFAULT_TIMEOUT_SECONDS

BYTES_PER_MB = 1024 * 1024
# Upper bound for MAX_FILES_PER_BATCH: a batch request body never lists more files than this.
MAX_FILES_PER_BATCH_CEILING = 1000
# Above 600 dpi, pages only get slower to read, not better.
MAX_OCR_DPI = 600


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    drive_api_key: SecretStr = Field(min_length=1)
    drive_request_timeout_seconds: float = Field(default=30.0, gt=0)
    max_file_size_mb: int = Field(default=25, gt=0)
    max_files_per_batch: int = Field(
        default=MAX_FILES_PER_BATCH, gt=0, le=MAX_FILES_PER_BATCH_CEILING
    )
    max_concurrent_files: int = Field(default=MAX_CONCURRENT_FILES, gt=0)
    max_seconds_per_pdf: float = Field(default=MAX_SECONDS_PER_PDF, gt=0)
    max_pdf_pages: int = Field(default=MAX_PDF_PAGES, gt=0)
    ocr_dpi: int = Field(default=OCR_DPI, gt=0, le=MAX_OCR_DPI)
    max_ocr_pages: int = Field(default=MAX_OCR_PAGES, gt=0)
    ocr_timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0)

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * BYTES_PER_MB


@lru_cache
def get_settings() -> Settings:
    return Settings()
