"""BodySizeLimitMiddleware: a body over the limit is refused before the app reads any of it."""

import json
from collections.abc import MutableMapping
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.body_limit import MAX_REQUEST_BODY_BYTES, TOO_LARGE_MESSAGE, BodySizeLimitMiddleware

LIMIT = 10


class RecordingApp:
    """Stands in for the app: records the body it receives."""

    def __init__(self) -> None:
        self.bodies: list[bytes] = []

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        message = await receive()
        self.bodies.append(message["body"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})


async def _call(
    app: RecordingApp, chunks: list[bytes], headers: list[tuple[bytes, bytes]] | None = None
) -> list[MutableMapping[str, Any]]:
    """Send the body in chunks, as a chunked upload would, and return what was answered."""
    messages = [
        {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ]
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "http", "method": "POST", "path": "/", "headers": headers or []}
    await BodySizeLimitMiddleware(app, max_bytes=LIMIT)(scope, receive, send)
    return sent


@pytest.mark.anyio
async def test_a_body_within_the_limit_reaches_the_app_whole() -> None:
    app = RecordingApp()

    sent = await _call(app, [b"12345", b"67890"])

    assert app.bodies == [b"1234567890"]
    assert sent[0]["status"] == 200


@pytest.mark.anyio
async def test_a_chunked_body_is_refused_as_soon_as_it_passes_the_limit() -> None:
    app = RecordingApp()

    sent = await _call(app, [b"123456", b"789012", b"never read"])

    assert app.bodies == []
    assert sent[0]["status"] == 413
    assert json.loads(sent[1]["body"]) == {"detail": TOO_LARGE_MESSAGE}


@pytest.mark.anyio
async def test_a_declared_length_over_the_limit_is_refused_unread() -> None:
    app = RecordingApp()

    sent = await _call(app, [b"small"], headers=[(b"content-length", b"999999")])

    assert app.bodies == []
    assert sent[0]["status"] == 413


@pytest.mark.anyio
async def test_a_false_small_length_does_not_get_a_large_body_through() -> None:
    app = RecordingApp()

    sent = await _call(app, [b"x" * (LIMIT + 1)], headers=[(b"content-length", b"1")])

    assert app.bodies == []
    assert sent[0]["status"] == 413


def test_the_api_refuses_a_huge_batch_request(client: TestClient) -> None:
    huge_id = "1" * MAX_REQUEST_BODY_BYTES

    response = client.post("/api/batches", json={"files": [{"id": huge_id}]})

    assert response.status_code == 413
    assert response.json() == {"detail": TOO_LARGE_MESSAGE}


def test_a_full_batch_of_the_largest_allowed_files_fits(client: TestClient) -> None:
    # 1000 files with IDs and resource keys at their longest: the most a real request sends.
    files = [{"id": "1" * 100, "resource_key": "0-" + "k" * 98} for _ in range(1000)]

    response = client.post("/api/batches", json={"files": files})

    assert response.status_code != 413
