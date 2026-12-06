# Third-party licences

This project is released under the [MIT licence](LICENSE). This file lists every dependency shipped with the application, its licence, and whether it can be used in a **closed-source commercial product**.

Versions are the ones pinned in `backend/uv.lock`. The licence of each package was read from its installed metadata, then checked by hand. To list them again:

```bash
cd backend
uv export --no-dev --no-hashes --no-emit-project | grep -E '^[a-z]' | sed 's/==.*//' \
  | xargs uv run --with pip-licenses pip-licenses --from=mixed --packages
```

## Runtime: direct dependencies

| Dependency | Version | Licence | Commercial use | Note |
|---|---|---|---|---|
| fastapi | 0.165.2 | MIT | Yes | Web framework |
| uvicorn | 0.55.0 | BSD-3-Clause | Yes | ASGI server |
| pydantic-settings | 2.16.4 | MIT | Yes | Settings from environment and `.env` |

## Runtime: transitive dependencies

| Dependency | Version | Licence | Commercial use | Note |
|---|---|---|---|---|
| annotated-doc | 0.0.7 | MIT | Yes | |
| annotated-types | 0.8.0 | MIT | Yes | |
| anyio | 4.16.0 | MIT | Yes | |
| click | 8.5.1 | BSD-3-Clause | Yes | |
| h11 | 0.16.0 | MIT | Yes | |
| idna | 3.21 | BSD-3-Clause | Yes | |
| opentelemetry-api | 1.46.1 | Apache-2.0 | Yes | Keep NOTICE file if redistributed |
| pydantic | 2.14.4 | MIT | Yes | |
| pydantic-core | 2.50.5 | MIT | Yes | |
| python-dotenv | 1.2.4 | BSD-3-Clause | Yes | |
| starlette | 1.10.0 | BSD-3-Clause | Yes | |
| typing-extensions | 4.16.0 | PSF-2.0 | Yes | |
| typing-inspection | 0.4.5 | MIT | Yes | |

## Development only (not shipped)

Used for linting, type checking and tests. They are never part of the running application.

| Tool | Licence | Note |
|---|---|---|
| ruff | MIT | |
| mypy | MIT | |
| pytest | MIT | |
| httpx2 | BSD-3-Clause | HTTP client behind FastAPI's `TestClient`, which Starlette now asks for instead of httpx |
| pre-commit | MIT | Installed separately, not through `uv.lock` |
