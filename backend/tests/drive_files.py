"""Google Drive's answers for single files, served by respx to the real Drive client.

Tests that run batches use the real DriveClient and the real extraction router: only Google
is replaced, since tests can't depend on a real folder, a key or the network.
"""

import asyncio
from collections.abc import Callable

import httpx
import respx

from app.services.drive.client import DRIVE_API_URL
from app.services.drive.models import SupportedMimeType
from tests.pdf_factory import make_pdf


def file_id(number: int) -> str:
    """A well-formed Drive file ID, different for each number."""
    return f"1FileId{number:04d}AbCdEfGhIjKl"


def report_text(identifier: str) -> str:
    """The text layer of the report served for a file: long enough to need no OCR."""
    return f"Typed report for file {identifier}"


class DriveFiles:
    """Answers Drive's metadata and download requests for the files a test adds.

    Downloads take a moment, so files of a batch overlap, and can be held with `gate` (an
    asyncio.Event) to keep files in progress. It counts how many run at once, and how many
    were cancelled; `wait_until` waits for those counts to reach a state.
    """

    def __init__(self, respx_mock: respx.MockRouter) -> None:
        self._respx_mock = respx_mock
        self.gate: asyncio.Event | None = None
        self.downloads: list[str] = []
        self.active = 0
        self.most_active = 0
        self.cancelled = 0
        self._changed = asyncio.Event()

    def add(
        self,
        identifier: str,
        *,
        name: str | None = None,
        content: bytes | None = None,
        mime_type: SupportedMimeType = SupportedMimeType.PDF,
        size: int | None = None,
    ) -> bytes:
        """Serve a file: by default a PDF named after its ID, whose text is report_text(ID).

        `size` is what Drive reports, the content's length unless given. Returns the content.
        """
        body = make_pdf([report_text(identifier)]) if content is None else content
        url = f"{DRIVE_API_URL}/files/{identifier}"
        # The download route first: the metadata route, with no query filter, would match it too.
        self._respx_mock.get(url, params={"alt": "media"}).mock(
            side_effect=lambda request: self._download(identifier, body)
        )
        metadata = {
            "id": identifier,
            "name": name or f"{identifier}.pdf",
            "mimeType": mime_type,
            "size": str(len(body) if size is None else size),
        }
        self._respx_mock.get(url).respond(json=metadata)
        return body

    def answer(self, identifier: str, response: httpx.Response | Exception) -> None:
        """Answer every request about a file with `response`, or raise it."""
        url = f"{DRIVE_API_URL}/files/{identifier}"
        if isinstance(response, Exception):
            self._respx_mock.get(url).mock(side_effect=response)
        else:
            self._respx_mock.get(url).mock(return_value=response)

    async def wait_until(self, condition: Callable[[], bool]) -> None:
        """Wait until `condition` holds, checking it each time a download starts or ends."""
        while not condition():
            self._changed.clear()
            await self._changed.wait()

    async def _download(self, identifier: str, body: bytes) -> httpx.Response:
        self.downloads.append(identifier)
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        self._changed.set()
        try:
            if self.gate is not None:
                await self.gate.wait()
            await asyncio.sleep(0.01)  # lets the other files start, if they may
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.active -= 1
            self._changed.set()
        return httpx.Response(200, content=body)
