"""Serves the built web page next to the API: one origin and one port, so no CORS.

The Docker image copies the frontend's build into the static folder. In development the folder
is absent: Vite serves the page and forwards /api here, so the API runs alone.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
INDEX_FILE = "index.html"


def mount_web_page(app: FastAPI, directory: Path = STATIC_DIR) -> bool:
    """Serve the page at / and its files beside it, if the folder holds a build.

    Call it after every router: a mount at / matches any path, so the API's routes must come
    first. A path neither matches still gets the API's JSON 404. Returns whether it mounted.
    """
    if not (directory / INDEX_FILE).is_file():
        return False
    app.mount("/", StaticFiles(directory=directory, html=True), name="web_page")
    return True
