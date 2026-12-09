# drive-to-text

A small web app that takes a public Google Drive folder link, lists its PDFs and images, and extracts their text: a PDF parser for native PDFs, OCR for images and scanned pages.

You paste a folder link, select files (one by one or *Select all*), choose the OCR languages (Arabic, French, English) and run the batch. Each file shows its status live (pending, processing, done, failed), and one failing file never stops the others. The text is shown per file with the method used, and the batch can be exported as JSON.

## Architecture

```mermaid
flowchart LR
    page["Web page<br/>React"] -- "list folder, run batch<br/>(live events back)" --> api["FastAPI"]
    api --> drive["Drive client"] --> google[("Google Drive API")]
    api --> batch["Batch runner<br/>4 files at once"] --> router["Extraction router"]
    router -- "PDF text layer" --> pdfium["pypdfium2"]
    router -- "images, scanned pages" --> tesseract["Tesseract"]
```

- `backend/app/api/` holds thin HTTP routes; `backend/app/services/` holds the logic (`drive`, `extraction`, `batch`).
- Each file is routed by its content, not its name:
  - PNG and JPEG go to OCR.
  - A PDF page with a text layer goes to the PDF parser.
  - A PDF page with almost no text (a scan) is rendered and sent to OCR.
- Progress is streamed to the page with server-sent events. In Docker, FastAPI also serves the page, so there is one port and no CORS.

## Technical choices

| Tool | Why |
|---|---|
| Python 3.12, FastAPI | Best PDF and OCR ecosystem; async downloads, validated requests, API docs at `/docs` |
| Google Drive API v3 + API key | Official and stable, with clear errors; public folders need no OAuth |
| pypdfium2 | Reads the text layer and renders scanned pages for OCR, in one library. Permissive licence (PyMuPDF is AGPL) |
| Tesseract 5 | Open source, self-hosted, with Arabic, French and English models. EasyOCR and PaddleOCR are much heavier |
| Server-sent events | Progress only goes from server to page, so SSE is enough; simpler than WebSockets |
| React + TypeScript + Vite | Selection, live status and results are real state; TypeScript types mirror the API |
| pytest, Vitest, ruff, mypy, ESLint | Tests and strict checks, run on every pull request by GitHub Actions |
| Docker (Alpine) + Compose | One command runs everything with Tesseract included. Alpine because Debian's Tesseract loads a GPL library |

Licences of every dependency: [LICENSES.md](LICENSES.md).

## Setup

1. Create a Google Drive API key (about 5 minutes, no billing): [docs/drive-api-key.md](docs/drive-api-key.md).
2. Copy the settings and set `DRIVE_API_KEY`. The other settings have defaults, described in `.env.example`.

   ```bash
   cp .env.example .env
   ```

## Run

With Docker (Tesseract included):

```bash
docker compose up --build
```

Then open http://localhost:8000.

Without Docker, you need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/) 22.12 or later, and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) 5 with the `eng`, `fra` and `ara` packs:

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload   # API on :8000
cd frontend && npm ci && npm run dev                            # page on http://localhost:5173
```

Tests:

```bash
cd backend && uv run pytest
cd frontend && npm test
```

## Known limits

- A Google API key is required. Only public folders are read, and subfolders are not opened.
- Nothing is stored on the server: closing the page stops the batch, so export the results first.
- Limits (configurable): 25 MB per file, 100 files per batch, 500 pages per PDF, 30 of them with OCR.
- OCR is weaker on photos and low-quality scans, and doesn't read handwriting.
- A wrong OCR language is caught only when the script differs (Arabic read as English, say): the page is read again with all languages and the file gets a warning. French read as English is not caught.
- Output is plain text: tables and layout are lost.
- The API has no login or rate limit, so run it locally or behind a proxy.

## Next steps

- A job queue and storage, so batches survive a reload or a restart.
- Subfolders, and layout-aware extraction (tables, reading order).
- Better OCR for Arabic photos and handwriting.
- Login, rate limiting, and end-to-end browser tests.

## Licence

MIT. See [LICENSE](LICENSE).
