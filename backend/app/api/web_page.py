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

    The page is the router's fallback, not a mount at /: a mount matches every path, so it
    would also take a request that an API route only refuses for its method, turning the 405
    for GET /api/folders into a 404. The fallback answers only paths no route knows; one that
    is not a file of the page still gets the API's JSON 404. Returns whether it is served.
    """
    if not (directory / INDEX_FILE).is_file():
        return False
    app.router.default = StaticFiles(directory=directory, html=True)
    return True
