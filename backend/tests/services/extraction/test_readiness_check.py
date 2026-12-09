"""OcrReadinessCheck with the real Tesseract: what it reports, and how long it trusts an answer.

Tesseract's install is changed for real (a folder with only the English pack), and the clock
is moved by hand, since a test can't wait 30 seconds. The two tests of probes arriving at
once hold the check with a checker that waits until released: the only way to keep a check
running on demand.
"""

import asyncio
import threading
from collections.abc import Sequence
from pathlib import Path

import pytest

from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.readiness import OcrReadinessCheck
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.ocr_support import TESSDATA_VARIABLE, installed_tessdata, requires_tesseract

pytestmark = pytest.mark.anyio

CACHE_SECONDS = 30.0


class ManualClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def readiness(clock: ManualClock) -> OcrReadinessCheck:
    return OcrReadinessCheck(TesseractOcrEngine(), cache_seconds=CACHE_SECONDS, clock=clock)


@requires_tesseract
async def test_ready_when_every_language_pack_is_installed(readiness: OcrReadinessCheck) -> None:
    status = await readiness.check()

    assert status.is_ready
    assert status.problem is None


@requires_tesseract
@pytest.mark.usefixtures("only_english_installed")
async def test_reports_a_missing_language_pack(readiness: OcrReadinessCheck) -> None:
    status = await readiness.check()

    assert not status.is_ready
    assert status.problem is not None
    assert "the language data for fra, ara is missing" in status.problem


@pytest.mark.parametrize(
    ("engine", "problem"),
    [
        pytest.param(
            TesseractOcrEngine(command="tesseract-that-does-not-exist"),
            "Tesseract is not installed",
            id="no-tesseract",
        ),
        pytest.param(
            TesseractOcrEngine(timeout_seconds=0.001),
            "did not list its language packs",
            id="hung",
            marks=requires_tesseract,  # the real Tesseract, stopped by its timeout
        ),
    ],
)
async def test_reports_why_ocr_cant_run(engine: TesseractOcrEngine, problem: str) -> None:
    status = await OcrReadinessCheck(engine).check()

    assert not status.is_ready
    assert status.problem is not None
    assert problem in status.problem


@requires_tesseract
async def test_an_answer_is_reused_until_it_is_too_old(
    readiness: OcrReadinessCheck,
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    assert (await readiness.check()).is_ready
    monkeypatch.setenv(TESSDATA_VARIABLE, str(tmp_path))  # every pack is now gone

    clock.now += CACHE_SECONDS - 1
    assert (await readiness.check()).is_ready  # the cached answer

    clock.now += 1
    assert not (await readiness.check()).is_ready  # checked again


@requires_tesseract
async def test_a_fixed_install_is_reported_ready_once_the_cache_expires(
    readiness: OcrReadinessCheck,
    clock: ManualClock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    packs = installed_tessdata()
    monkeypatch.setenv(TESSDATA_VARIABLE, str(tmp_path))
    assert not (await readiness.check()).is_ready

    monkeypatch.setenv(TESSDATA_VARIABLE, str(packs))  # the packs are installed again
    clock.now += CACHE_SECONDS

    assert (await readiness.check()).is_ready


class HeldChecker:
    """Holds every check until released, counting how many run at once."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.running = 0
        self.most_running = 0
        self.calls = 0

    def check_languages(self, languages: Sequence[OcrLanguage]) -> None:
        self.calls += 1
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        self.release.wait(timeout=5)
        self.running -= 1


async def test_probes_that_arrive_together_share_one_check() -> None:
    checker = HeldChecker()
    readiness = OcrReadinessCheck(checker)

    probes = [asyncio.create_task(readiness.check()) for _ in range(5)]
    await asyncio.sleep(0.05)  # every probe is now waiting on the first check
    checker.release.set()
    statuses = await asyncio.gather(*probes)

    assert all(status.is_ready for status in statuses)
    assert checker.calls == 1
    assert checker.most_running == 1


async def test_a_probe_that_gives_up_does_not_drop_the_check() -> None:
    checker = HeldChecker()
    readiness = OcrReadinessCheck(checker)

    impatient = asyncio.create_task(readiness.check())
    await asyncio.sleep(0.05)  # the check is running in its thread
    impatient.cancel()
    await asyncio.sleep(0)
    patient = asyncio.create_task(readiness.check())  # arrives while the first check runs
    await asyncio.sleep(0.05)
    checker.release.set()

    assert (await patient).is_ready
    assert checker.calls == 1  # it joined the running check instead of starting another
    assert (await readiness.check()).is_ready  # and the answer was cached
    assert checker.calls == 1
