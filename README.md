# drive-to-text

A small web application that takes a public Google Drive folder link, lists the PDFs and images it contains, and extracts their text through the right pipeline: a PDF parser for native PDFs, OCR for images and scanned pages.

> Work in progress. Setup instructions, architecture and design choices will be documented here as the project takes shape.

## Development

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you) and [pre-commit](https://pre-commit.com/).

```bash
# Backend: install dependencies and run the API on http://localhost:8000
cd backend
uv sync
uv run uvicorn app.main:app --reload

# Checks (the same ones CI runs)
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

Install the git hooks once per clone, from the repository root:

```bash
pre-commit install
```

This adds file checks, ruff and mypy before each commit, and rejects commit messages that don't follow [Conventional Commits](https://www.conventionalcommits.org/).

## Licence

MIT. See [LICENSE](LICENSE). Third-party licences are listed in [LICENSES.md](LICENSES.md).
