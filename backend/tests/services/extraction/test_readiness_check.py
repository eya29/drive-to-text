"""OcrReadinessCheck: what it reports, how long it trusts an answer, and one check at a time."""

import asyncio
import subprocess
import threading
from collections.abc import Sequence

import pytest

from app.services.extraction.ocr import OcrLanguage
from app.services.extraction.readiness import OcrReadinessCheck
from app.services.extraction.tesseract import TesseractOcrEngine
from tests.fakes import FakeRunner

ALL_PACKS = b"List of available languages (3):\nara\neng\nfra\n"
CACHE_SECONDS = 30.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def runner() -> FakeRunner:
    return FakeRunner(stdout=ALL_PACKS)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def readiness(runner: FakeRunner, clock: FakeClock) -> OcrReadinessCheck:
    return OcrReadinessCheck(
        TesseractOcrEngine(run=runner), cache_seconds=CACHE_SECONDS, clock=clock
    )


@pytest.mark.anyio
async def test_ready_when_every_language_pack_is_installed(readiness: OcrReadinessCheck) -> None:
    status = await readiness.check()

    assert status.is_ready
    assert status.problem is None


@pytest.mark.parametrize(
    ("runner_answer", "problem"),
    [
        pytest.param(FakeRunner(stdout=b"List (2):\neng\nfra\n"), "ara", id="missing-pack"),
        pytest.param(FakeRunner(error=FileNotFoundError()), "not installed", id="no-tesseract"),
        pytest.param(
            FakeRunner(error=subprocess.TimeoutExpired("tesseract", 10)), "in time", id="hung"
        ),
    ],
)
@pytest.mark.anyio
async def test_reports_why_ocr_cant_run(runner_answer: FakeRunner, problem: str) -> None:
    status = await OcrReadinessCheck(TesseractOcrEngine(run=runner_answer)).check()

    assert not status.is_ready
    assert status.problem is not None
    assert problem in status.problem


@pytest.mark.anyio
async def test_an_answer_is_reused_until_it_is_too_old(
    readiness: OcrReadinessCheck, runner: FakeRunner, clock: FakeClock
) -> None:
    await readiness.check()
    clock.now += CACHE_SECONDS - 1
    await readiness.check()
    assert len(runner.calls) == 1

    clock.now += 1
    await readiness.check()
    assert len(runner.calls) == 2


@pytest.mark.anyio
async def test_a_fixed_install_is_reported_ready_once_the_cache_expires(
    readiness: OcrReadinessCheck, runner: FakeRunner, clock: FakeClock
) -> None:
    runner.error = FileNotFoundError()
    assert not (await readiness.check()).is_ready

    runner.error = None
    clock.now += CACHE_SECONDS

    assert (await readiness.check()).is_ready


class SlowChecker:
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


@pytest.mark.anyio
async def test_probes_that_arrive_together_share_one_check() -> None:
    checker = SlowChecker()
    readiness = OcrReadinessCheck(checker)

    probes = [asyncio.create_task(readiness.check()) for _ in range(5)]
    await asyncio.sleep(0.05)  # every probe is now waiting on the first check
    checker.release.set()
    statuses = await asyncio.gather(*probes)

    assert all(status.is_ready for status in statuses)
    assert checker.calls == 1
    assert checker.most_running == 1


@pytest.mark.anyio
async def test_a_probe_that_gives_up_does_not_drop_the_check() -> None:
    checker = SlowChecker()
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
