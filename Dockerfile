# One image for the whole app: FastAPI serves the API and the built web page on port 8000.
#
#   docker compose up --build        (reads .env, see README)
#
# Two stages: Node builds the page, then a small Alpine Python image runs it with Tesseract.
# Node and the frontend's dev tools stay in the first stage and are not shipped.

# --- 1. Build the web page ----------------------------------------------------------------
FROM node:24-slim AS web

WORKDIR /frontend
# Dependencies first: this layer is reused until package-lock.json changes.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- 2. Run the API with Tesseract --------------------------------------------------------
# Alpine, not Debian: Debian's Tesseract loads libjbig0, which is GPL-2.0+, through libtiff,
# and the app ships nothing GPL at runtime. Alpine builds libtiff without JBIG. The Alpine
# release is pinned, so Tesseract's version only changes when this line does.
FROM python:3.12-alpine3.25 AS app

# Tesseract and the three languages the app reads (LICENSES.md lists what this installs).
RUN apk add --no-cache \
        tesseract-ocr tesseract-ocr-data-ara tesseract-ocr-data-eng tesseract-ocr-data-fra

# The uv version CI uses, so the image installs exactly what uv.lock pins, the way CI does.
COPY --from=ghcr.io/astral-sh/uv:0.10.12 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
# Dependencies first, then the code: a code change doesn't reinstall them.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/app ./app
RUN uv sync --locked --no-dev
# The app serves the page from /app/static when it holds a build (app/api/web_page.py).
COPY --from=web /frontend/dist ./static

# Never run as root: the app only reads its own files and talks to Google over HTTPS.
RUN adduser -D -H -u 10001 -s /sbin/nologin drive-to-text
USER drive-to-text

EXPOSE 8000

# Ready, not only alive: it fails while Tesseract or a language pack is missing. The answer is
# cached by the app, so this probe is cheap. While starting, it probes every 2 s, so the
# container is reported healthy within seconds instead of after the first 30 s interval.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=2s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=4)"]

# One worker: OCR already uses several cores per worker (MAX_CONCURRENT_FILES), and the
# readiness answer is cached per process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
