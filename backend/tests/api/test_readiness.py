"""GET /api/health/ready: ready only when Tesseract runs with every OCR language pack."""

import subprocess

import pytest
from fastapi.testclient import TestClient

from app.api.health import UNAVAILABLE_MESSAGE
from tests.fakes import FakeRunner

TWO_PACKS = b"List of available languages (2):\neng\nfra\n"  # Arabic is missing


def test_ready_when_tesseract_has_every_language(client: TestClient, tesseract: FakeRunner) -> None:
    response = client.get("/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "detail": None}
    [(args, _, _)] = tesseract.calls
    assert args == ["tesseract", "--list-langs"]


@pytest.mark.parametrize(
    ("tesseract_answer", "logged_reason"),
    [
        pytest.param(FakeRunner(stdout=TWO_PACKS), "ara", id="missing-pack"),
        pytest.param(FakeRunner(error=FileNotFoundError()), "not installed", id="no-tesseract"),
        pytest.param(
            FakeRunner(error=subprocess.TimeoutExpired("tesseract", 10)), "in time", id="hung"
        ),
    ],
)
def test_unavailable_answers_503_and_logs_why(
    client: TestClient,
    tesseract: FakeRunner,
    caplog: pytest.LogCaptureFixture,
    tesseract_answer: FakeRunner,
    logged_reason: str,
) -> None:
    tesseract.stdout, tesseract.error = tesseract_answer.stdout, tesseract_answer.error

    response = client.get("/api/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "detail": UNAVAILABLE_MESSAGE}
    assert logged_reason in caplog.text


def test_the_answer_does_not_say_how_the_server_is_installed(
    client: TestClient, tesseract: FakeRunner
) -> None:
    tesseract.stdout = TWO_PACKS

    detail = client.get("/api/health/ready").json()["detail"]

    assert "ara" not in detail
    assert "Tesseract" not in detail


def test_probing_often_starts_tesseract_once(client: TestClient, tesseract: FakeRunner) -> None:
    for _ in range(3):
        assert client.get("/api/health/ready").status_code == 200

    assert len(tesseract.calls) == 1
