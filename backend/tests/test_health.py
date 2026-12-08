"""The liveness endpoint, the version it reports, and the 404 for unknown routes."""

from fastapi.testclient import TestClient

from app.api.health import UNKNOWN_VERSION, installed_version
from app.main import create_app


def test_health_reports_ok_and_version() -> None:
    client = TestClient(create_app())

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == installed_version()
    assert body["version"] != UNKNOWN_VERSION


def test_version_falls_back_when_package_is_not_installed() -> None:
    assert installed_version("package-that-is-not-installed") == UNKNOWN_VERSION


def test_unknown_route_returns_404() -> None:
    client = TestClient(create_app())

    response = client.get("/api/does-not-exist")

    assert response.status_code == 404
