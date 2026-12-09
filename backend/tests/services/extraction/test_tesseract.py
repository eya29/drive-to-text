"""TesseractOcrEngine failures, produced with the real Tesseract wherever they can be.

A missing program, a missing language pack and a timeout are all real. Only a Tesseract that
fails for another reason can't be made to happen on demand, so those two tests use a fake
process runner.
"""

import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from PIL import Image

from app.services.extraction.errors import (
    OcrFailedError,
    OcrTimeoutError,
    OcrUnavailableError,
)
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.tesseract import CommandRunner, TesseractOcrEngine, run_command
from tests.ocr_support import requires_tesseract

ENGLISH, FRENCH, ARABIC = OcrLanguage.ENGLISH, OcrLanguage.FRENCH, OcrLanguage.ARABIC
MISSING_COMMAND = "tesseract-that-does-not-exist"


def _page() -> Image.Image:
    return Image.new("L", (30, 20), "white")


def _failing_tesseract(stderr: bytes) -> CommandRunner:
    """Stands in for a Tesseract that exits with an error of its own."""

    def run(
        args: Sequence[str], stdin: bytes, timeout_seconds: float
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args, returncode=1, stdout=b"", stderr=stderr)

    return run


def test_requires_at_least_one_language() -> None:
    with pytest.raises(ValueError, match="at least one OCR language"):
        TesseractOcrEngine().recognise(_page(), [])


def test_reports_missing_tesseract_as_unavailable() -> None:
    engine = TesseractOcrEngine(command=MISSING_COMMAND)

    with pytest.raises(OcrUnavailableError, match="Tesseract is not installed"):
        engine.recognise(_page(), [ENGLISH])


def test_reports_tesseract_that_cannot_start_as_unavailable(tmp_path: Path) -> None:
    # A folder in place of the program: found, but the system refuses to run it.
    engine = TesseractOcrEngine(command=str(tmp_path))

    with pytest.raises(OcrUnavailableError, match="could not be started"):
        engine.recognise(_page(), [ENGLISH])


@requires_tesseract
def test_stops_after_the_timeout() -> None:
    engine = TesseractOcrEngine(timeout_seconds=0.001)

    with pytest.raises(OcrTimeoutError, match=r"longer than 0\.001 seconds"):
        engine.recognise(_page(), [ENGLISH])


@requires_tesseract
@pytest.mark.usefixtures("only_english_installed")
def test_reports_missing_language_pack_as_unavailable() -> None:
    with pytest.raises(OcrUnavailableError, match="language data for ara is missing"):
        TesseractOcrEngine().recognise(_page(), [ARABIC])


@requires_tesseract
@pytest.mark.usefixtures("only_english_installed")
def test_reports_every_missing_pack_even_when_tesseract_carries_on_with_the_others() -> None:
    # Tesseract reads with the packs it could load and exits with 0: the text is unreliable.
    with pytest.raises(OcrUnavailableError, match="language data for ara, fra is missing"):
        TesseractOcrEngine().recognise(_page(), [ARABIC, FRENCH, ENGLISH])


def test_reports_other_tesseract_errors_with_their_detail() -> None:
    runner = _failing_tesseract(b"Error in pixReadMem: Unknown format")

    with pytest.raises(OcrFailedError) as raised:
        TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH])

    assert raised.value.detail == "Error in pixReadMem: Unknown format"
    assert "save it again" in str(raised.value)


# --- installed language packs ----------------------------------------------------


@requires_tesseract
def test_check_languages_accepts_installed_packs() -> None:
    TesseractOcrEngine().check_languages(list(OcrLanguage))


@requires_tesseract
@pytest.mark.usefixtures("only_english_installed")
def test_check_languages_names_every_missing_pack_once() -> None:
    with pytest.raises(OcrUnavailableError, match="language data for fra, ara is missing"):
        TesseractOcrEngine().check_languages([ENGLISH, FRENCH, ARABIC, FRENCH])


def test_check_languages_reports_missing_tesseract() -> None:
    with pytest.raises(OcrUnavailableError, match="Tesseract is not installed"):
        TesseractOcrEngine(command=MISSING_COMMAND).check_languages([ENGLISH])


def test_check_languages_reports_a_failing_tesseract() -> None:
    runner = _failing_tesseract(b"error")

    with pytest.raises(OcrUnavailableError, match="could not list its language packs"):
        TesseractOcrEngine(run=runner).check_languages([ENGLISH])


# --- the real process runner ------------------------------------------------------


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_run_command_passes_stdin_and_captures_both_outputs() -> None:
    code = "import sys; print(len(sys.stdin.buffer.read())); print('warn', file=sys.stderr)"

    result = run_command(_python(code), b"12345", timeout_seconds=30)

    assert (result.returncode, result.stdout.strip(), result.stderr.strip()) == (0, b"5", b"warn")


def test_run_command_limits_tesseract_to_one_thread() -> None:
    code = "import os; print(os.environ['OMP_THREAD_LIMIT'])"

    assert run_command(_python(code), b"", timeout_seconds=30).stdout.strip() == b"1"


def test_run_command_kills_the_process_after_the_timeout() -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        run_command(_python("import time; time.sleep(30)"), b"", timeout_seconds=0.5)
