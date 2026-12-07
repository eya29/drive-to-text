# drive-to-text

A small web application that takes a public Google Drive folder link, lists the PDFs and images it contains, and extracts their text through the right pipeline: a PDF parser for native PDFs, OCR for images and scanned pages.

> Work in progress. Setup instructions, architecture and design choices will be documented here as the project takes shape.

## Configuration

Settings are read from a `.env` file at the repository root. Start from the template:

```bash
cp .env.example .env
```

The only required value is `DRIVE_API_KEY`, a Google Drive API key. [docs/drive-api-key.md](docs/drive-api-key.md) explains how to create one in about five minutes (no OAuth, no billing).

## Development

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you), [pre-commit](https://pre-commit.com/), and [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) 5 with the English, French and Arabic language packs, on your `PATH`:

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

The OCR tests run the real Tesseract on images drawn in the test code. Without Tesseract they are skipped locally, but CI always runs them.

Tests that call the real Drive API are skipped by default. To run them, export `DRIVE_API_KEY` and `DRIVE_TEST_FOLDER_URL` in your shell (the test does not read `.env`), then run `uv run pytest -m live`. See [docs/drive-api-key.md](docs/drive-api-key.md#3-check-the-key).

Install the git hooks once per clone, from the repository root:

```bash
pre-commit install
```

This adds file checks, ruff and mypy before each commit, and rejects commit messages that don't follow [Conventional Commits](https://www.conventionalcommits.org/).

## Licence

MIT. See [LICENSE](LICENSE). Third-party licences are listed in [LICENSES.md](LICENSES.md).
