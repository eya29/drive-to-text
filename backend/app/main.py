"""Application factory.

Run locally with: uv run uvicorn app.main:app --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI

from app.api import batches, folders, health
from app.api.body_limit import BodySizeLimitMiddleware
from app.api.dependencies import build_services
from app.api.errors import register_error_handlers
from app.api.web_page import STATIC_DIR, mount_web_page
from app.config import Settings, get_settings

API_PREFIX = "/api"


def create_app(settings: Settings | None = None, *, static_dir: Path = STATIC_DIR) -> FastAPI:
    """Build the app. Settings are read at startup, from the environment unless given.

    The web page is served from static_dir when it holds a build, as in the Docker image.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app_settings = settings or get_settings()
        timeout = httpx.Timeout(app_settings.drive_request_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as http:
            app.state.services = build_services(app_settings, http)
            yield

    app = FastAPI(
        title="Drive-to-Text",
        summary="List a public Google Drive folder and extract text from its PDFs and images.",
        lifespan=lifespan,
    )
    app.add_middleware(BodySizeLimitMiddleware)
    register_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(folders.router, prefix=API_PREFIX)
    app.include_router(batches.router, prefix=API_PREFIX)
    mount_web_page(app, static_dir)
    return app


app = create_app()
