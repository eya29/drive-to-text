"""GET /api/health/ready with the real Tesseract: ready only with every OCR language pack."""

import pytest
from fastapi.testclient import TestClient

from app.api.health import UNAVAILABLE_MESSAGE
from tests.ocr_support import requires_tesseract

pytestmark = requires_tesseract


def test_ready_when_tesseract_has_every_language(client: TestClient) -> None:
    response = client.get("/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "detail": None}


@pytest.mark.usefixtures("only_english_installed")
def test_unavailable_answers_503_and_logs_why(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = client.get("/api/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "detail": UNAVAILABLE_MESSAGE}
    assert "the language data for fra, ara is missing" in caplog.text


@pytest.mark.usefixtures("only_english_installed")
def test_the_answer_does_not_say_how_the_server_is_installed(client: TestClient) -> None:
    detail = client.get("/api/health/ready").json()["detail"]

    assert "ara" not in detail
    assert "Tesseract" not in detail
