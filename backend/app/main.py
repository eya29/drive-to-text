"""Application factory.

Run locally with: uv run uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api import health

API_PREFIX = "/api"


def create_app() -> FastAPI:
    app = FastAPI(
        title="Drive-to-Text",
        summary="List a public Google Drive folder and extract text from its PDFs and images.",
    )
    app.include_router(health.router, prefix=API_PREFIX)
    return app


app = create_app()
