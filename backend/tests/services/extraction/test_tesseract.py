"""TesseractOcrEngine with a fake process runner: arguments, output and every failure."""

import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from io import BytesIO

import pytest
from PIL import Image

from app.services.extraction.errors import (
    OcrFailedError,
    OcrTimeoutError,
    OcrUnavailableError,
)
from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.tesseract import TesseractOcrEngine, run_command

ENGLISH, FRENCH, ARABIC = OcrLanguage.ENGLISH, OcrLanguage.FRENCH, OcrLanguage.ARABIC


@dataclass
class FakeRunner:
    """Records each call and answers with a fixed result, or raises a fixed error."""

    stdout: bytes = b""
    stderr: bytes = b""
    returncode: int = 0
    error: Exception | None = None
    calls: list[tuple[list[str], bytes, float]] = field(default_factory=list)

    def __call__(
        self, args: Sequence[str], stdin: bytes, timeout_seconds: float
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append((list(args), stdin, timeout_seconds))
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(args, self.returncode, self.stdout, self.stderr)


def _page() -> Image.Image:
    return Image.new("L", (30, 20), "white")


def test_runs_tesseract_on_stdin_and_stdout_with_the_languages() -> None:
    runner = FakeRunner()

    TesseractOcrEngine(command="/opt/tesseract", run=runner).recognise(_page(), [FRENCH, ENGLISH])

    args, _, _ = runner.calls[0]
    assert args == ["/opt/tesseract", "stdin", "stdout", "-l", "fra+eng"]


def test_drops_repeated_languages_and_keeps_their_order() -> None:
    runner = FakeRunner()

    TesseractOcrEngine(run=runner).recognise(_page(), [ARABIC, ENGLISH, ARABIC])

    args, _, _ = runner.calls[0]
    assert args[-1] == "ara+eng"


def test_sends_the_image_as_png() -> None:
    runner = FakeRunner()

    TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH])

    _, stdin, _ = runner.calls[0]
    sent = Image.open(BytesIO(stdin))
    assert (sent.format, sent.size) == ("PNG", (30, 20))


def test_applies_the_timeout() -> None:
    runner = FakeRunner()

    TesseractOcrEngine(timeout_seconds=12.5, run=runner).recognise(_page(), [ENGLISH])

    _, _, timeout_seconds = runner.calls[0]
    assert timeout_seconds == 12.5


def test_returns_cleaned_text() -> None:
    runner = FakeRunner(stdout="Facture n° 12  \r\nTotal : 30 €\r\n\x0c".encode())

    text = TesseractOcrEngine(run=runner).recognise(_page(), [FRENCH])

    assert text == "Facture n° 12\nTotal : 30 €"


def test_replaces_invalid_utf8_instead_of_failing() -> None:
    runner = FakeRunner(stdout=b"Total \xff 30")

    assert TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH]) == "Total � 30"


def test_requires_at_least_one_language() -> None:
    with pytest.raises(ValueError, match="at least one OCR language"):
        TesseractOcrEngine(run=FakeRunner()).recognise(_page(), [])


# --- failures -------------------------------------------------------------------


def test_reports_missing_tesseract_as_unavailable() -> None:
    runner = FakeRunner(error=FileNotFoundError("tesseract"))

    with pytest.raises(OcrUnavailableError, match="Tesseract is not installed"):
        TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH])


def test_reports_tesseract_that_cannot_start_as_unavailable() -> None:
    runner = FakeRunner(error=PermissionError("tesseract"))

    with pytest.raises(OcrUnavailableError, match="could not be started"):
        TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH])


def test_reports_missing_language_pack_as_unavailable() -> None:
    runner = FakeRunner(
        returncode=1,
        stderr=b"Error opening data file ara.traineddata\nFailed loading language 'ara'\n",
    )

    with pytest.raises(OcrUnavailableError, match="language data for ara is missing"):
        TesseractOcrEngine(run=runner).recognise(_page(), [ARABIC])


def test_reports_a_missing_pack_even_when_tesseract_carries_on_with_the_others() -> None:
    # Tesseract reads with the packs it could load and exits with 0: the text is unreliable.
    runner = FakeRunner(
        returncode=0,
        stdout=b"sul SJ So le VII",
        stderr=b"Error opening data file ara.traineddata\nFailed loading language 'ara'\n",
    )

    with pytest.raises(OcrUnavailableError, match="language data for ara is missing"):
        TesseractOcrEngine(run=runner).recognise(_page(), [ARABIC, FRENCH])


def test_names_every_missing_pack() -> None:
    runner = FakeRunner(
        returncode=0,
        stderr=b"Failed loading language 'ara'\nFailed loading language 'fra'\n",
    )

    with pytest.raises(OcrUnavailableError, match="language data for ara, fra is missing"):
        TesseractOcrEngine(run=runner).recognise(_page(), [ARABIC, FRENCH, ENGLISH])


def test_stops_after_the_timeout() -> None:
    runner = FakeRunner(error=subprocess.TimeoutExpired("tesseract", 30))

    with pytest.raises(OcrTimeoutError, match="longer than 30 seconds"):
        TesseractOcrEngine(timeout_seconds=30, run=runner).recognise(_page(), [ENGLISH])


def test_reports_other_tesseract_errors_with_their_detail() -> None:
    runner = FakeRunner(returncode=1, stderr=b"Error in pixReadMem: Unknown format")

    with pytest.raises(OcrFailedError) as raised:
        TesseractOcrEngine(run=runner).recognise(_page(), [ENGLISH])

    assert raised.value.detail == "Error in pixReadMem: Unknown format"
    assert "Save it again as PNG or JPEG" in str(raised.value)


def test_missing_command_on_a_real_system_is_unavailable() -> None:
    engine = TesseractOcrEngine(command="tesseract-that-does-not-exist")

    with pytest.raises(OcrUnavailableError, match="Tesseract is not installed"):
        engine.recognise(_page(), [ENGLISH])


# --- installed language packs ----------------------------------------------------

LIST_LANGS_OUTPUT = (
    b'List of available languages in "/usr/share/tesseract-ocr/5/tessdata/" (4):\r\n'
    b"ara\r\neng\r\nfra\r\nosd\r\n"
)


def test_check_languages_accepts_installed_packs() -> None:
    runner = FakeRunner(stdout=LIST_LANGS_OUTPUT)

    TesseractOcrEngine(run=runner).check_languages(list(OcrLanguage))

    args, _, _ = runner.calls[0]
    assert args == ["tesseract", "--list-langs"]


def test_check_languages_names_every_missing_pack() -> None:
    runner = FakeRunner(stdout=b"List of available languages (1):\neng\n")

    with pytest.raises(OcrUnavailableError, match="language data for fra, ara is missing"):
        TesseractOcrEngine(run=runner).check_languages([ENGLISH, FRENCH, ARABIC, FRENCH])


def test_check_languages_ignores_the_header_line() -> None:
    # The first line is always the header, even when it looks like a pack name.
    runner = FakeRunner(stdout=b"eng\n")

    with pytest.raises(OcrUnavailableError, match="language data for eng is missing"):
        TesseractOcrEngine(run=runner).check_languages([ENGLISH])


def test_check_languages_reports_a_failing_tesseract() -> None:
    runner = FakeRunner(returncode=1, stderr=b"error")

    with pytest.raises(OcrUnavailableError, match="could not list its language packs"):
        TesseractOcrEngine(run=runner).check_languages([ENGLISH])


def test_check_languages_reports_missing_tesseract() -> None:
    runner = FakeRunner(error=FileNotFoundError("tesseract"))

    with pytest.raises(OcrUnavailableError, match="Tesseract is not installed"):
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
