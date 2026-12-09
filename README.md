# drive-to-text

A small web application that takes a public Google Drive folder link, lists the PDFs and images it contains, and extracts their text through the right pipeline: a PDF parser for native PDFs, OCR for images and scanned pages.

What it does:

1. **Paste a folder link.** Bad, private or missing links get a message that says how to fix them.
2. **See the PDFs and images** (PDF, PNG, JPG, JPEG) with their type and size. Other items, such as subfolders and Google Docs, are counted and set aside.
3. **Select files** one by one or with *Select all*, and pick the OCR languages: Arabic, French and English.
4. **Run the batch** and watch each file go from *pending* to *processing* to *done* or *failed*, live. One failing file never stops the others.
5. **Read the text** of each file page by page, with the method used for each page (PDF parser or OCR), and **export the batch as JSON**.

Scanned PDFs, and scanned pages inside a typed PDF, are detected and sent to OCR automatically.

## Architecture

```mermaid
flowchart LR
    page["Web page<br/>React + TypeScript"] -- "POST /api/folders" --> api
    page -- "POST /api/batches<br/>(live events back)" --> api
    subgraph app ["FastAPI app: one process, one port"]
        api["API layer<br/>app/api"] --> drive["drive<br/>Drive client"]
        api --> batch["batch<br/>runner: 4 files at once"]
        batch --> drive
        batch --> extraction["extraction<br/>router"]
    end
    drive -- "HTTPS, API key" --> google[("Google Drive API v3")]
    extraction -- "text layer, page images" --> pdfium["pypdfium2"]
    extraction -- "images, scanned pages" --> tesseract["Tesseract 5<br/>ara, fra, eng"]
```

- **Backend layers.** `app/api/` holds thin HTTP routers with no business logic. `app/services/` holds the logic and knows nothing about HTTP: `drive` reads folders, `extraction` reads files, `batch` runs a selection. Each service has its own errors, and each message is written for the user.
- **A batch, step by step.**
  1. The page posts the selected file IDs and languages.
  2. The API checks the selection before anything starts, then streams one event each time a file's status changes, and the JSON export at the end.
  3. For each file, the file's type and size are read again from Drive, never taken from the browser.
  4. The file is downloaded with a size cap.
  5. It is read in a worker thread.
- **How a file is routed.** The decision comes from the file's content (its first bytes), never from its name. A renamed file can't reach the wrong extractor.

  | Content | Read with |
  |---|---|
  | PNG or JPEG | OCR |
  | PDF page with a text layer | PDF parser |
  | PDF page with fewer than 20 visible characters (scanned or blank) | Rendered at 300 dpi, then OCR |
  | PDF page at least 80% covered by an image, with fewer than 200 characters (a scan with a "Scanned with…" line on top) | OCR |
  | Anything else (an HTML error page, a renamed file) | Refused: that file fails with a message |

- **One origin.** In Docker, FastAPI also serves the built page, so the page and the API share one port and need no CORS. In development, Vite forwards `/api` to the backend.

## Technical choices

Each choice records why it was made and what was set aside. Every shipped dependency allows closed-source commercial use; [LICENSES.md](LICENSES.md) lists them all.

### Backend

| Tool | Why | Set aside |
|---|---|---|
| **Python 3.12** | The best ecosystem for PDF and OCR work. | |
| **FastAPI** + **uvicorn** | <ul><li>Async: downloads overlap while files are read.</li><li>Pydantic validates every request.</li><li>OpenAPI docs come for free at `/docs`.</li><li>Dependency injection keeps routes thin and testable.</li></ul> | |
| **Pydantic v2**, **pydantic-settings** | Typed, validated request models and settings. A bad setting stops the app at startup with a clear message, and the API key is a `SecretStr`, so it never prints. | |
| **httpx** | Async HTTP client with streaming, so a download is stopped as soon as it passes the size limit. | |
| **Google Drive API v3 with an API key** | Official and stable. It returns each file's type and size, paginates, and gives clear error codes for private or missing folders. Public folders need no user login, as the brief asks. The key travels in a header, never in a URL. | Scraping Drive's web pages or `gdown`: they break when Google changes its pages, and their errors are vague. OAuth: not needed for public folders. |
| **pypdfium2** (Google's PDFium) | One library reads the text layer and renders pages to images for OCR. It's fast, and Apache-2.0 / BSD-3-Clause. | PyMuPDF: AGPL-3.0, so a web app built on it must publish its source. pdfplumber: it can't render pages, so a second library would be needed. |
| **Tesseract 5** | Open source (Apache-2.0), runs on your own machine, and has official Arabic, French and English models. | EasyOCR and PaddleOCR: they pull in PyTorch or Paddle and multi-gigabyte images, too heavy for this POC. Surya: GPL code. Cloud OCR: documents would leave the machine, and the brief prefers self-hosted tools. |
| **Tesseract called directly**, not through pytesseract | The image goes in through a pipe and the text comes back the same way, so no temporary files are written. The command is injected, so tests can replace it. | pytesseract: its licence is fine, but it adds nothing here. |
| **Pillow** | Opens PNG and JPEG files and prepares them for OCR: it turns phone photos upright and puts transparent backgrounds on white. It refuses images too large to decode safely. | |
| **Server-sent events** for live progress | Progress only goes one way, from the server to the page, and SSE does that over plain HTTP. The page reads the stream with `fetch`, because the browser's `EventSource` can't send the selection as a POST body. | WebSockets: two-way, more than needed. Polling: slower, and the server would have to store each batch. |
| **No database** | A batch lives as long as its stream; the page keeps the results and exports them. Nothing to install or clean up. | A job store (Redis): see [Next steps](#next-steps). |

### Frontend

| Tool | Why | Set aside |
|---|---|---|
| **React 19** | The page has real state: the selection, each file's live status and the results. Components keep it manageable. | A single HTML file with a small library: lighter, but harder to keep clean as the states grow. |
| **TypeScript (strict)** | Its types mirror the API's models, so the page and the API agree on the data, and mistakes show up before the page runs. | |
| **Vite** | A fast development server, an optimised build, and a proxy to the API in development. | |
| **No state library, no router** | Two small reducers and four hooks hold the state. The screen follows from the state, so there are no URLs to route. | Redux and React Router: more code without a problem to solve here. |
| **Self-hosted fonts** (@fontsource), including Noto Naskh Arabic | The page makes no request to a font service, and Arabic results display correctly. | |

### Quality and delivery

| Tool | Why |
|---|---|
| **uv** | Installs exactly what `uv.lock` pins, fast, and installs the right Python version. |
| **ruff**, **mypy** (strict) | Lint, formatting and strict type checks for the backend. |
| **pytest** + **respx** | <ul><li>Tests run the real PDF parser, the real Tesseract and the real Drive client.</li><li>Only Google is replaced: respx answers its requests, so tests need no key or network.</li><li>Test PDFs and images are built in code.</li></ul> |
| **Vitest**, **Testing Library**, **ESLint** (strict, type-checked), **Prettier** | Frontend tests in a simulated browser page, driving the page as a user would, plus linting and formatting. |
| **pre-commit** and **Conventional Commits** | The same checks before each commit, and commit messages that read as a history. |
| **GitHub Actions** | Every pull request runs: <ul><li>the backend and frontend checks;</li><li>a commit-message check;</li><li>a licence check against an allow-list;</li><li>a Docker build that reads files inside the image.</li></ul> |
| **Docker**, multi-stage, on **Alpine** | One command runs everything, with Tesseract included. Node only builds the page and is not shipped. Alpine is used because Debian's Tesseract loads a GPL library (libjbig0) and Alpine's doesn't. The image is also smaller. |
| **Docker Compose** | `docker compose up --build`, with the settings read from `.env` when the container starts, never stored in the image. |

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

## Known limits

- **A Google API key is needed.** It takes a few minutes to create ([guide](docs/drive-api-key.md)); without it, the app can't read any folder.
- **Public folders only, one level deep.** Subfolders are not opened. They are counted with the items set aside, as are Google Docs, Sheets and Slides.
- **Nothing is stored on the server.** The results live in the page:
  - reloading or closing the tab stops the batch, and its results are lost unless exported;
  - restarting the server stops the batches that were running;
  - the app runs as one process.
- **Limits per batch**, all configurable in `.env`:
  - 25 MB per file;
  - 100 files per batch;
  - 4 files read at once;
  - 500 pages per PDF, 30 of them with OCR;
  - 120 seconds per PDF.

  Over a limit, a file fails, or its result names the pages left out.
- **OCR quality follows the scan.** Clean scans read well. Photos, low-resolution scans and Arabic photos read less well. Handwriting is not supported.
- **Scanned pages are spotted by how little text they hold.** A PDF whose text layer is garbage (broken font encodings) has plenty of characters, so it is read as text, not sent to OCR.
- **Plain text only.** Tables and multi-column layouts lose their structure.
- **Password-protected PDFs are refused** with a message.
- **No login and no rate limit on the API.** Anyone who can reach the app uses your API key's quota. Run it locally, or behind a proxy that adds both.

## Next steps

- **A job store and queue** (Redis with RQ or Arq): batches that survive a reload or a restart, and more than one server process.
- **Subfolders**, opened recursively with a depth limit.
- **Layout-aware extraction** (tables, reading order), for example with Docling. Check its models' licences first.
- **Better OCR** for Arabic photos and handwriting (for example PaddleOCR or fine-tuned models), with a confidence score per page.
- **Detect garbage text layers**, using character statistics, and send those pages to OCR.
- **Login and rate limiting**, before the app is exposed beyond one machine.
- **Browser tests** of the whole flow (for example Playwright).
- **Questions over the extracted text** (search, RAG). The JSON export already carries the text page by page, ready to be split into chunks.

## Licence

MIT. See [LICENSE](LICENSE). Third-party licences are listed in [LICENSES.md](LICENSES.md).
