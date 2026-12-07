"""GET /api/health/ready: ready only when Tesseract runs with every OCR language pack."""

import subprocess

from fastapi.testclient import TestClient

from tests.fakes import FakeRunner


def test_ready_when_tesseract_has_every_language(client: TestClient, tesseract: FakeRunner) -> None:
    response = client.get("/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "detail": None}
    [(args, _, _)] = tesseract.calls
    assert args == ["tesseract", "--list-langs"]


def test_unavailable_when_a_language_pack_is_missing(
    client: TestClient, tesseract: FakeRunner
) -> None:
    tesseract.stdout = b"List of available languages (2):\neng\nfra\n"

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "ara" in response.json()["detail"]


def test_unavailable_when_tesseract_is_not_installed(
    client: TestClient, tesseract: FakeRunner
) -> None:
    tesseract.error = FileNotFoundError("tesseract")

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    assert "not installed" in response.json()["detail"]


def test_unavailable_when_tesseract_does_not_answer_in_time(
    client: TestClient, tesseract: FakeRunner
) -> None:
    tesseract.error = subprocess.TimeoutExpired("tesseract", 10)

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "in time" in response.json()["detail"]


def test_probing_often_starts_tesseract_once(client: TestClient, tesseract: FakeRunner) -> None:
    for _ in range(3):
        assert client.get("/api/health/ready").status_code == 200

    assert len(tesseract.calls) == 1
