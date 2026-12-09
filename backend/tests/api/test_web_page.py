"""The built web page, served beside the API when the static folder holds a build."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.web_page import mount_web_page
from app.main import create_app

INDEX_HTML = '<!doctype html><title>Drive-to-Text</title><script src="/assets/app.js"></script>'
APP_JS = "console.log('page');"


@pytest.fixture
def build(tmp_path: Path) -> Path:
    """A frontend build as Vite lays it out: index.html, and hashed files under assets/."""
    (tmp_path / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text(APP_JS, encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(build: Path) -> TestClient:
    # Not entered as a context manager: these requests need no services, so startup never runs.
    return TestClient(create_app(static_dir=build))


def test_serves_the_page_at_the_root(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == INDEX_HTML


def test_serves_the_files_the_page_loads(client: TestClient) -> None:
    response = client.get("/assets/app.js")

    assert response.status_code == 200
    assert response.text == APP_JS


@pytest.mark.parametrize("path", ["/api/health", "/docs", "/openapi.json"])
def test_the_api_and_its_docs_still_answer_first(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 200


def test_an_unknown_api_path_still_gets_a_json_404(client: TestClient) -> None:
    response = client.get("/api/nothing-here")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_a_wrong_method_on_an_api_path_still_gets_a_405(client: TestClient) -> None:
    response = client.get("/api/folders")  # the route only takes POST

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"


def test_the_page_can_not_be_left_through_its_folder(client: TestClient) -> None:
    assert client.get("/assets/..%2F..%2Fpyproject.toml").status_code == 404


def test_without_a_build_nothing_is_mounted(tmp_path: Path) -> None:
    app = FastAPI()

    assert mount_web_page(app, tmp_path) is False
    assert TestClient(app).get("/").status_code == 404
