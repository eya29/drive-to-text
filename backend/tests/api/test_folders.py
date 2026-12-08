"""POST /api/folders: list a folder, or answer with a status and a message for the user."""

import logging

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.api.errors import retry_after_header
from app.services.drive.client import DRIVE_API_URL, FOLDER_MIME_TYPE

FOLDER_ID = "1FolderIdAbCdEfGhIjKlMnOp"
FOLDER_LINK = f"https://drive.google.com/drive/folders/{FOLDER_ID}?usp=sharing"
FOLDER_URL = f"{DRIVE_API_URL}/files/{FOLDER_ID}"
LIST_URL = f"{DRIVE_API_URL}/files"


def _google_error(
    status: int, reason: str, headers: dict[str, str] | None = None
) -> httpx.Response:
    body = {"error": {"code": status, "message": "error", "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body, headers=headers)


def test_lists_the_pdfs_and_images_of_a_folder(
    respx_mock: respx.MockRouter, client: TestClient
) -> None:
    respx_mock.get(FOLDER_URL).respond(
        json={"id": FOLDER_ID, "name": "Invoices", "mimeType": FOLDER_MIME_TYPE}
    )
    respx_mock.get(LIST_URL).respond(
        json={
            "files": [
                {
                    "id": "1ReportIdAbCdEf",
                    "name": "report.pdf",
                    "mimeType": "application/pdf",
                    "size": "2048",
                },
                {
                    "id": "1NotesIdAbCdEfG",
                    "name": "notes",
                    "mimeType": "application/vnd.google-apps.document",
                },
            ]
        }
    )

    response = client.post("/api/folders", json={"url": FOLDER_LINK})

    assert response.status_code == 200
    assert response.json() == {
        "folder": {"id": FOLDER_ID, "name": "Invoices"},
        "files": [
            {
                "id": "1ReportIdAbCdEf",
                "name": "report.pdf",
                "mime_type": "application/pdf",
                "size_bytes": 2048,
                "resource_key": None,
            }
        ],
        "skipped_count": 1,
    }


def test_a_link_with_a_malformed_resource_key_is_a_bad_request(
    respx_mock: respx.MockRouter, client: TestClient
) -> None:
    response = client.post("/api/folders", json={"url": f"{FOLDER_LINK}&resourcekey=0-a%2Cb"})

    assert response.status_code == 400
    assert "resource key" in response.json()["detail"]
    assert not respx_mock.calls


def test_an_unexpected_google_answer_is_logged_for_the_operator(
    respx_mock: respx.MockRouter, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    respx_mock.get(FOLDER_URL).mock(return_value=httpx.Response(418))

    with caplog.at_level(logging.WARNING, logger="app.api.errors"):
        client.post("/api/folders", json={"url": FOLDER_LINK})

    assert "HTTP 418" in caplog.text


def test_a_link_that_is_not_a_drive_folder_is_a_bad_request(client: TestClient) -> None:
    response = client.post("/api/folders", json={"url": "https://example.com/folder"})

    assert response.status_code == 400
    assert "not a Google Drive folder link" in response.json()["detail"]


@pytest.mark.parametrize(
    ("google_answer", "status", "message"),
    [
        pytest.param(_google_error(404, "notFound"), 404, "isn't shared publicly", id="private"),
        pytest.param(_google_error(403, "forbidden"), 403, "refused access", id="denied"),
        pytest.param(
            _google_error(400, "keyInvalid"), 503, "API key is invalid", id="server-api-key"
        ),
        pytest.param(
            _google_error(403, "dailyLimitExceeded"), 503, "usage limit", id="daily-quota"
        ),
        pytest.param(httpx.Response(500), 503, "could not be reached", id="google-down"),
        pytest.param(httpx.Response(418), 502, "could not read", id="unexpected"),
    ],
)
def test_drive_errors_get_a_status_and_the_users_message(
    respx_mock: respx.MockRouter,
    client: TestClient,
    google_answer: httpx.Response,
    status: int,
    message: str,
) -> None:
    respx_mock.get(FOLDER_URL).mock(return_value=google_answer)

    response = client.post("/api/folders", json={"url": FOLDER_LINK})

    assert response.status_code == status
    assert message in response.json()["detail"]


def test_a_rate_limit_passes_googles_wait_time_on(
    respx_mock: respx.MockRouter, client: TestClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(
        return_value=_google_error(429, "rateLimitExceeded", headers={"Retry-After": "7"})
    )

    response = client.post("/api/folders", json={"url": FOLDER_LINK})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "7"


def test_a_link_too_long_to_be_real_is_refused(client: TestClient) -> None:
    response = client.post("/api/folders", json={"url": "https://drive.google.com/" + "a" * 3000})

    assert response.status_code == 422
    assert response.json()["detail"].startswith("The request could not be read (url: ")


def test_a_request_that_is_not_json_gets_a_message(client: TestClient) -> None:
    response = client.post(
        "/api/folders", content=b"not json", headers={"content-type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["detail"].startswith(
        "The request could not be read (the body is not valid JSON)."
    )


@pytest.mark.parametrize(
    ("seconds", "header"),
    [
        pytest.param(0.0, 1, id="zero-waits-one-second"),
        pytest.param(0.4, 1, id="part-of-a-second-waits-one"),
        pytest.param(2.5, 3, id="rounded-up"),
        pytest.param(7.0, 7, id="whole-seconds-kept"),
        pytest.param(10_000.0, 3600, id="capped-at-an-hour"),
        pytest.param(float("inf"), 3600, id="too-many-digits-to-parse"),
    ],
)
def test_retry_after_is_never_shorter_than_googles_wait(seconds: float, header: int) -> None:
    assert retry_after_header(seconds) == header


def test_a_retry_after_too_long_to_parse_still_gets_a_429(
    respx_mock: respx.MockRouter, client: TestClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(
        return_value=_google_error(429, "rateLimitExceeded", headers={"Retry-After": "9" * 400})
    )

    response = client.post("/api/folders", json={"url": FOLDER_LINK})

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3600"


def test_a_rate_limit_with_no_wait_still_asks_for_one_second(
    respx_mock: respx.MockRouter, client: TestClient
) -> None:
    respx_mock.get(FOLDER_URL).mock(
        return_value=_google_error(429, "rateLimitExceeded", headers={"Retry-After": "0"})
    )

    response = client.post("/api/folders", json={"url": FOLDER_LINK})

    assert response.headers["Retry-After"] == "1"
