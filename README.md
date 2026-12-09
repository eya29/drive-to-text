# drive-to-text

A small web application that takes a public Google Drive folder link, lists the PDFs and images it contains, and extracts their text through the right pipeline: a PDF parser for native PDFs, OCR for images and scanned pages.

> Work in progress. Setup instructions, architecture and design choices will be documented here as the project takes shape.

## Configuration

Settings are read from a `.env` file at the repository root. Start from the template:

```bash
cp .env.example .env
```

The only required value is `DRIVE_API_KEY`, a Google Drive API key. [docs/drive-api-key.md](docs/drive-api-key.md) explains how to create one in about five minutes (no OAuth, no billing). Every other setting (batch size, files processed at once, time and page limits, OCR resolution) has a default, documented in `.env.example`.

## Run with Docker

The quickest way to run the whole app. It needs only [Docker](https://docs.docker.com/get-docker/) with Compose. Tesseract and its language packs come in the image.

```bash
cp .env.example .env        # then set DRIVE_API_KEY in .env
docker compose up --build
```

Open http://localhost:8000. One container serves the web page and the API (with its documentation at `/docs`). The container reads `.env` when it starts, so the API key is never stored in the image. To use another port, change the left side of `"8000:8000"` in `docker-compose.yml`.

The image builds the web page with Node in a first stage, then runs the app on Alpine Linux as a non-root user. Docker reports the container healthy once Tesseract answers with the Arabic, English and French packs (`/api/health/ready`).

## API

Interactive documentation is served at `/docs` once the API runs.

| Endpoint | What it does |
|---|---|
| `POST /api/folders` | Body `{"url": "<folder link>"}`. Returns the folder's name, its PDFs, PNGs and JPEGs (`id`, `name`, `mime_type`, `size_bytes`, `resource_key`) and `skipped_count`, the other items left out. |
| `POST /api/batches` | Body `{"files": [{"id": "...", "resource_key": null}], "languages": ["ara", "fra", "eng"]}` (`languages` defaults to all three). Streams [server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html), described below. |
| `GET /api/health` | Liveness: `{"status": "ok", "version": "..."}`. |
| `GET /api/health/ready` | Readiness: 200 when Tesseract runs with the `ara`, `eng` and `fra` packs, 503 when OCR can't run (the server log says why). The answer is cached for 30 seconds. |

A batch streams two kinds of events:

- `file`, each time a file's status changes: `pending` for every file first, then `processing`, then `done` with its `text`, `pages` (each with `page`, `method` and `text`), `method` (`pdf_parser`, `ocr` or `pdf_parser+ocr`) and `warnings`, or `failed` with an `error` message for the user.
- `complete`, once every file is done or failed: the JSON export, with `generated_at`, `languages`, the `total`, `done` and `failed` counts, and every file's final result in the order selected.

```text
event: file
data: {"file_id":"1AbC...","status":"done","name":"invoice.pdf","kind":"pdf","method":"pdf_parser","text":"Invoice 42 ...","pages":[{"page":1,"method":"pdf_parser","text":"Invoice 42 ..."}],"warnings":[],"error":null}

event: complete
data: {"generated_at":"2026-12-07T10:00:00Z","languages":["ara","fra","eng"],"total":1,"done":1,"failed":0,"files":[...]}
```

Errors are answered as `{"detail": "<message for the user>"}`: 400 for a bad link or a batch that can't start (no file, too many files, no language), 413 for a request body over 512 KiB, 422 for a request the API can't read (a missing field, an unknown language, a value over its limits), 404 for a private or missing folder, 403 when Google refuses access, 429 when Google limits requests (with its `Retry-After`), 503 when Google Drive or the server's API key can't be used, 502 for any other answer from Google.

## Development

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you), [Node.js](https://nodejs.org/) 22.12 or later (24 recommended, see `frontend/.nvmrc`), [pre-commit](https://pre-commit.com/), and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) 5 with the English, French and Arabic language packs, on your `PATH`:

| System | Install Tesseract |
|---|---|
| Debian / Ubuntu | `sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra tesseract-ocr-ara` |
| macOS | `brew install tesseract tesseract-lang` |
| Windows | The [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki): tick French and Arabic under *Additional language data*, then add `C:\Program Files\Tesseract-OCR` to `PATH` |

Check with `tesseract --list-langs`: the list must include `ara`, `eng` and `fra`.

```bash
# Backend: install dependencies and run the API on http://localhost:8000
cd backend
uv sync
uv run uvicorn app.main:app --reload

# Checks (the same ones CI runs)
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

```bash
# Frontend, in a second terminal: open http://localhost:5173
# Vite forwards /api to the backend on port 8000, so the backend must be running too.
cd frontend
npm ci
npm run dev

# Checks (the same ones CI runs)
npm run lint && npm run format:check && npm run typecheck && npm test && npm run build
```

Tests replace only Google Drive, whose answers [respx](https://lundberg.github.io/respx/) serves to the real Drive client: everything else runs for real, Tesseract included, on PDFs and images drawn in the test code. The tests that need Tesseract are skipped on a machine without it, but CI always runs them.

Tests that call the real Drive API are skipped by default. To run them, export `DRIVE_API_KEY` and `DRIVE_TEST_FOLDER_URL` in your shell (the test does not read `.env`), then run `uv run pytest -m live`. See [docs/drive-api-key.md](docs/drive-api-key.md#3-check-the-key).

Install the git hooks once per clone, from the repository root:

```bash
pre-commit install
```

This adds file checks, ruff and mypy before each commit, and rejects commit messages that don't follow [Conventional Commits](https://www.conventionalcommits.org/).

## Licence

MIT. See [LICENSE](LICENSE). Third-party licences are listed in [LICENSES.md](LICENSES.md).
