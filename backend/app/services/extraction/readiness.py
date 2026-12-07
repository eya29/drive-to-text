"""Whether OCR can run: Tesseract answers and has every language pack.

Health probes may call this every second, and anyone can call the endpoint. Each check
starts a Tesseract process in a worker thread, the pool that extraction also uses, so the
answer is cached for a while and only one check runs at a time, even when the probes that
asked for it give up waiting.
"""

import asyncio
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.services.extraction.errors import OcrTimeoutError, OcrUnavailableError
from app.services.extraction.ocr import OcrLanguage

# Long enough that frequent probes rarely start Tesseract, short enough that a fixed
# install is reported ready within the next probe or two.
CACHE_SECONDS = 30.0
# `tesseract --list-langs` answers in milliseconds; a check never holds a thread for long.
CHECK_TIMEOUT_SECONDS = 10.0
CHECK_TIMED_OUT_MESSAGE = (
    "Tesseract did not list its language packs in time. Check that `tesseract --list-langs` "
    "runs on the server, and that the server is not overloaded."
)


class LanguageChecker(Protocol):
    def check_languages(self, languages: Sequence[OcrLanguage]) -> None: ...


@dataclass(frozen=True)
class OcrStatus:
    problem: str | None = None  # why OCR can't run, for the operator; None when it can

    @property
    def is_ready(self) -> bool:
        return self.problem is None


class OcrReadinessCheck:
    """Checks that OCR can run with every language, at most once per CACHE_SECONDS."""

    def __init__(
        self,
        checker: LanguageChecker,
        *,
        cache_seconds: float = CACHE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._checker = checker
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._status: OcrStatus | None = None
        self._checked_at = 0.0
        self._running: asyncio.Task[OcrStatus] | None = None

    async def check(self) -> OcrStatus:
        if self._status is not None and self._clock() - self._checked_at < self._cache_seconds:
            return self._status
        # Callers that arrive during a check wait for it and share its answer. The check is
        # shielded: a probe that times out stops waiting, but the check still finishes and is
        # cached, rather than leaving its thread running and the next probe starting another.
        if self._running is None:
            self._running = asyncio.create_task(self._refresh())
        return await asyncio.shield(self._running)

    async def _refresh(self) -> OcrStatus:
        try:
            self._status = await asyncio.to_thread(self._check_now)
            self._checked_at = self._clock()
            return self._status
        finally:
            self._running = None

    def _check_now(self) -> OcrStatus:
        try:
            self._checker.check_languages(list(OcrLanguage))
        except OcrUnavailableError as error:
            return OcrStatus(problem=str(error))
        except OcrTimeoutError:
            # Its own message is about images; this one says what failed here.
            return OcrStatus(problem=CHECK_TIMED_OUT_MESSAGE)
        return OcrStatus()
