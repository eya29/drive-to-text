"""Refuse request bodies over a size limit before any of them is parsed.

The size checks on request fields (an ID's length, the number of files) run only once the
whole body has been read and parsed as JSON, so they can't stop a client that sends
gigabytes. Neither FastAPI nor uvicorn limits body size, so this middleware does: it reads
the body itself, up to the limit, and hands it on to the app only if it fits.
"""

from http import HTTPStatus

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The largest real request is a full batch: 1000 files of about 250 bytes each.
MAX_REQUEST_BODY_BYTES = 512 * 1024
TOO_LARGE_MESSAGE = "The request is too large. Select fewer files and try again."
CONTENT_LENGTH_HEADER = b"content-length"


class BodySizeLimitMiddleware:
    """Answers 413 to a request whose body is over max_bytes, counting what is received."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        # Content-Length is checked first, so an honest large request is refused unread.
        if _declared_length(scope) > self._max_bytes:
            await _too_large(scope, receive, send)
            return
        # The header can lie or be absent (chunked bodies): the bytes themselves are counted.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":  # the client left before sending it all
                return
            body += message.get("body", b"")
            if len(body) > self._max_bytes:
                await _too_large(scope, receive, send)
                return
            if not message.get("more_body", False):
                break
        await self._app(scope, _replay(bytes(body), receive), send)


def _declared_length(scope: Scope) -> int:
    for name, value in scope["headers"]:
        if name == CONTENT_LENGTH_HEADER:
            return int(value) if value.isdigit() else 0
    return 0


async def _too_large(scope: Scope, receive: Receive, send: Send) -> None:
    response = JSONResponse(
        status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE, content={"detail": TOO_LARGE_MESSAGE}
    )
    await response(scope, receive, send)


def _replay(body: bytes, receive: Receive) -> Receive:
    """The body already read, then whatever the client sends next (a disconnect)."""
    sent = False

    async def replayed() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replayed
