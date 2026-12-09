"""Fixtures shared by every test: async tests on asyncio, and a Tesseract missing packs."""

import shutil
from pathlib import Path

import pytest

from tests.ocr_support import ENGLISH_PACK, TESSDATA_VARIABLE, installed_tessdata


@pytest.fixture
def anyio_backend() -> str:
    """Run @pytest.mark.anyio tests on asyncio only (the app does not use trio)."""
    return "asyncio"


@pytest.fixture
def only_english_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Points the real Tesseract at a folder holding only the English pack.

    A real install that lacks the Arabic and French packs, for the tests of that failure.
    """
    shutil.copy(installed_tessdata() / ENGLISH_PACK, tmp_path / ENGLISH_PACK)
    monkeypatch.setenv(TESSDATA_VARIABLE, str(tmp_path))
