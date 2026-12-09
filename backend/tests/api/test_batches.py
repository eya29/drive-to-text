"""POST /api/batches: the stream of file statuses, the export, and batches that can't start.

The batch runs for real on PDFs that respx serves as Google Drive would.
"""

import asyncio
import json
from collections.abc import MutableMapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
import respx
from fastapi.testclient import TestClient

from app.api.dependencies import Services, get_services
from app.main import create_app
from tests.drive_files import DriveFiles, file_id, report_text

ALL_LANGUAGES = ["ara", "fra", "eng"]


@dataclass(frozen=True)
class Event:
    name: str
    data: Any


def _events(stream: str) -> list[Event]:
    """Parse a text/event-stream body as a browser would. Comment lines are skipped."""
    events = []
    for block in stream.replace("\r\n", "\n").split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in block.splitlines() if line and not line.startswith(":")
        )
        if fields:
            events.append(Event(fields.get("event", "message"), json.loads(fields["data"])))
    return events


def _post_batch(client: TestClient, body: dict[str, Any]) -> list[Event]:
    response = client.post("/api/batches", json=body)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return _events(response.text)


def _selection(*numbers: int) -> list[dict[str, str]]:
    return [{"id": file_id(number)} for number in numbers]


def _serve(drive_files: DriveFiles, *numbers: int) -> list[dict[str, str]]:
    """Serve a readable PDF for each number, and return the selection that picks them."""
    for number in numbers:
        drive_files.add(file_id(number))
    return _selection(*numbers)


def test_streams_each_files_status_then_the_export(
    client: TestClient, drive_files: DriveFiles
) -> None:
    events = _post_batch(client, {"files": _serve(drive_files, 1, 2), "languages": ["fra", "eng"]})

    file_events = [event for event in events if event.name == "file"]
    assert [event.data["status"] for event in file_events[:2]] == ["pending", "pending"]
    for number in (1, 2):
        statuses = [e.data["status"] for e in file_events if e.data["file_id"] == file_id(number)]
        assert statuses == ["pending", "processing", "done"]
    assert events[-1].name == "complete"
    assert len(events) == 7  # 3 events per file, then the export


def test_a_done_event_carries_the_text_page_by_page(
    client: TestClient, drive_files: DriveFiles
) -> None:
    events = _post_batch(client, {"files": _serve(drive_files, 1)})

    done = next(e.data for e in events if e.name == "file" and e.data["status"] == "done")
    text = report_text(file_id(1))
    assert done == {
        "file_id": file_id(1),
        "status": "done",
        "name": f"{file_id(1)}.pdf",
        "kind": "pdf",
        "method": "pdf_parser",
        "text": text,
        "pages": [{"page": 1, "method": "pdf_parser", "text": text}],
        "warnings": [],
        "error": None,
    }


def test_the_export_keeps_the_selection_order_and_counts_the_outcomes(
    client: TestClient, drive_files: DriveFiles, services: Services
) -> None:
    selection = _serve(drive_files, 3, 2, 1)
    drive_files.add(file_id(2), size=5_000_000)  # above the 1 MB limit of these tests

    events = _post_batch(client, {"files": selection})

    export = events[-1].data
    assert [file["file_id"] for file in export["files"]] == [file_id(n) for n in (3, 2, 1)]
    assert [file["status"] for file in export["files"]] == ["done", "failed", "done"]
    assert (export["total"], export["done"], export["failed"]) == (3, 2, 1)
    assert export["files"][1]["error"].startswith("This file is 5.0 MB, above the 1.0 MB limit")
    assert datetime.fromisoformat(export["generated_at"]) == services.clock()


def test_all_three_languages_are_used_when_none_are_given(
    client: TestClient, drive_files: DriveFiles
) -> None:
    events = _post_batch(client, {"files": _serve(drive_files, 1)})

    assert events[-1].data["languages"] == ALL_LANGUAGES


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param({"files": []}, "No file was selected", id="no-file"),
        pytest.param(
            {"files": [{"id": "1FileId\nFAKE LOG LINE"}]}, "not from this folder", id="malformed-id"
        ),
        pytest.param(
            {"files": _selection(*range(101))}, "101 files were selected", id="too-many-files"
        ),
        pytest.param(
            {"files": _selection(1), "languages": []}, "No OCR language", id="no-language"
        ),
    ],
)
def test_a_batch_that_cant_start_gets_an_error_answer_not_a_stream(
    client: TestClient, respx_mock: respx.MockRouter, body: dict[str, Any], message: str
) -> None:
    response = client.post("/api/batches", json=body)

    assert response.status_code == 400
    assert response.headers["content-type"] == "application/json"
    assert message in response.json()["detail"]
    assert not respx_mock.calls  # Google was never asked


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"files": _selection(1), "languages": ["deu"]}, id="unknown-language"),
        pytest.param({"files": [{"id": "1" * 201}]}, id="id-too-long"),
        pytest.param({"files": _selection(*range(1001))}, id="body-too-large"),
        pytest.param({}, id="no-files-field"),
    ],
)
def test_a_malformed_request_is_refused_with_a_message(
    client: TestClient, body: dict[str, Any]
) -> None:
    response = client.post("/api/batches", json=body)

    assert response.status_code == 422
    assert response.json().keys() == {"detail"}
    assert "Reload the page" in response.json()["detail"]


def test_a_refused_request_names_the_field_without_echoing_its_value(client: TestClient) -> None:
    response = client.post("/api/batches", json={"files": _selection(1), "languages": ["xx<b>"]})

    detail = response.json()["detail"]
    assert detail.startswith("The request could not be read (languages.0: Input should be")
    assert "xx<b>" not in detail


@pytest.mark.parametrize("status", ["400", "422"])
def test_the_api_docs_show_batch_errors_as_json(status: str) -> None:
    spec = create_app().openapi()

    content = spec["paths"]["/api/batches"]["post"]["responses"][status]["content"]
    assert list(content) == ["application/json"]
    reference = content["application/json"]["schema"]["$ref"]
    assert reference.removeprefix("#/components/schemas/") in spec["components"]["schemas"]


@pytest.mark.anyio
async def test_a_client_that_leaves_stops_the_batch(
    services: Services, drive_files: DriveFiles
) -> None:
    # TestClient reads whole responses, so the app is called directly, as a server would.
    selection = _serve(drive_files, 1, 2)
    drive_files.gate = asyncio.Event()  # never set: downloads wait until cancelled
    app = create_app()
    app.dependency_overrides[get_services] = lambda: services
    body = json.dumps({"files": selection}).encode()
    request_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        # The tab is closed once both files are downloading: each first fetches its details
        # from Drive, so a disconnect sent earlier could find one still doing that.
        await drive_files.wait_until(lambda: drive_files.active == 2)
        return {"type": "http.disconnect"}

    async def send(_message: MutableMapping[str, Any]) -> None:
        """The response is not read: only the disconnect matters."""

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": "/api/batches",
        "raw_path": b"/api/batches",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
        "scheme": "http",
        "root_path": "",
    }
    await asyncio.wait_for(app(scope, receive, send), timeout=5)

    # The stream may have been paused between two events when the client left. Then the
    # batch stops as the abandoned stream is closed, a moment after the response ends.
    await asyncio.wait_for(drive_files.wait_until(lambda: drive_files.cancelled == 2), timeout=5)
    assert drive_files.active == 0  # both downloads stopped
