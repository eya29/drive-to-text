# Third-party licences

This project is released under the [MIT licence](LICENSE). This file lists every dependency shipped with the application, its licence, and whether it can be used in a **closed-source commercial product**.

Versions are the ones pinned in `backend/uv.lock` and `frontend/package-lock.json`. The licence of each package was read from its installed metadata, then checked by hand. To list the backend's again:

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
| httpx | 0.29.0 | BSD-3-Clause | Yes | HTTP client for the Drive API |
| pypdfium2 | 5.15.2 | BSD-3-Clause / Apache-2.0 | Yes | PDF text layer and page rendering. Bundles a PDFium build, see below |
| pillow | 13.0.0 | MIT-CMU | Yes | Decodes PNG and JPEG files and prepares them for OCR. Bundles image libraries, see below |

### Inside the pypdfium2 wheel

pypdfium2 ships a compiled PDFium (BSD-3-Clause / Apache-2.0) together with the libraries it is built from. Their licence texts are installed with the package (`pypdfium2-*.dist-info/licenses/BUILD_LICENSES/`). All are permissive and allow closed-source commercial use, provided the notices are kept:

| Library | Licence |
|---|---|
| FreeType | FreeType Licence (FTL), BSD-style with attribution. FreeType is also offered under GPL-2.0; the FTL option applies here |
| libjpeg-turbo | IJG / BSD-3-Clause / zlib |
| libpng, zlib | libpng / zlib |
| OpenJPEG, libtiff | BSD-2-Clause / libtiff (BSD-style) |
| Little CMS, HarfBuzz, simdutf, fast_float | MIT |
| ICU | Unicode licence (ICU) |
| Abseil, Highway, dragonbox | Apache-2.0 (dragonbox also Boost-1.0) |
| Anti-Grain Geometry 2.3 | BSD-style |
| Brotli | MIT |
| libyuv | BSD-3-Clause |
| LLVM libc | Apache-2.0 with LLVM Exceptions |

The table covers the wheels this project uses: musllinux (the Docker image, checked in the built image), manylinux (CI) and Windows (checked on a development install). The musllinux wheel also bundles libgcc and libstdc++, under GPL-3.0 with the GCC Runtime Library Exception, which allows linking them into closed-source software; its `pbin_musl` folder holds musl's licence (MIT). The `android` folder applies to Android builds only. The `v8_xfa` folder (V8 and its libraries) applies only to PDFium builds with JavaScript and XFA forms enabled; this build has neither.

### Inside the Pillow wheel

Pillow's wheels ship compiled image libraries. Their licence texts are installed with the package (`pillow-*.dist-info/licenses/LICENSE`), and all are permissive:

| Library | Licence |
|---|---|
| libjpeg-turbo | IJG / BSD-3-Clause / zlib |
| libpng, zlib-ng | libpng / zlib |
| libtiff | libtiff (BSD-style) |
| libwebp | BSD-3-Clause |
| libavif, with dav1d and libyuv | BSD-2-Clause / BSD-3-Clause |
| OpenJPEG | BSD-2-Clause |
| FreeType | FreeType Licence (FTL). The GPL-2.0 alternative does not apply |
| HarfBuzz, raqm, Little CMS, Brotli | MIT |
| xz (liblzma) | 0BSD |
| libxcb (Linux wheels, screen capture only) | MIT (X11) |
| libbsd, libmd (musllinux wheel, the Docker image) | BSD-3-Clause, BSD-2-Clause, ISC, public domain |

Two copyleft libraries appear in Pillow's SBOM (`pillow-*.dist-info/sboms/`) but are **not shipped** in the wheels:
- **libimagequant** (GPL-3.0) is not compiled in; `PIL.features.check("libimagequant")` returns `False`.
- **FriBiDi** (LGPL-2.1) is not bundled. Pillow loads a copy already installed on the system, at run time, only to draw right-to-left text. The app never draws text; only the tests do, to build Arabic test images.

## Runtime: frontend (shipped in the built page)

These are bundled into the files the browser downloads. To list them again: `cd frontend && npm ls --omit=dev --all`.

| Dependency | Version | Licence | Commercial use | Note |
|---|---|---|---|---|
| react | 19.3.1 | MIT | Yes | User interface |
| react-dom | 19.3.1 | MIT | Yes | Renders the interface in the browser |
| scheduler | 0.28.0 | MIT | Yes | Used by react-dom |
| @fontsource/inter | 5.3.1 | OFL-1.1 | Yes | Body text font. Served with the app, so no request goes to a font service |
| @fontsource/space-grotesk | 5.3.1 | OFL-1.1 | Yes | Heading font |
| @fontsource/jetbrains-mono | 5.3.1 | OFL-1.1 | Yes | Labels and file types |
| @fontsource/noto-naskh-arabic | 5.3.1 | OFL-1.1 | Yes | Arabic text in the results |

The SIL Open Font License allows bundling the fonts in a commercial product, closed-source included. The fonts may not be sold on their own, and their licence text must travel with them: it is in each package's `LICENSE` file.

## Runtime: system programs

Installed with the operating system's package manager, not through `uv.lock`. The app runs Tesseract as a separate program and exchanges data through pipes; it does not link to it.

| Program | Licence | Commercial use | Note |
|---|---|---|---|
| Tesseract OCR 5 | Apache-2.0 | Yes | Text recognition for images and scanned pages. Keep its licence notice when redistributed |
| Tesseract language data (`eng`, `fra`, `ara`) | Apache-2.0 | Yes | Trained models from the `tessdata` repositories |
| Leptonica | BSD-2-Clause | Yes | Image library Tesseract is built on |

## Runtime: the Docker image

The image runs on `python:3.12-alpine3.25`, the official Python image on Alpine Linux, with the Tesseract packages above added by `apk`. The licences below are the ones Alpine's package metadata declares (`apk list --installed`), checked against what Tesseract and the app actually load.

**Why Alpine and not Debian:** on Debian, Tesseract's image library (Leptonica) loads libtiff, which is built with libjbig0, a GPL-2.0-or-later library. It would be loaded every time Tesseract runs. Alpine builds libtiff without JBIG, so nothing GPL is linked into Tesseract.

Packages added with Tesseract (42):

| Libraries | Licence | Commercial use |
|---|---|---|
| tesseract-ocr, tesseract-ocr-data-ara, -eng, -fra | Apache-2.0 | Yes |
| leptonica | BSD-2-Clause (Alpine lists it as "custom") | Yes |
| tiff | libtiff (BSD-style) | Yes |
| libjpeg-turbo, libpng, giflib, libwebp, libwebpmux, libsharpyuv, zstd-libs, brotli-libs, pcre2, libbsd, libmd, libexpat, libeconf | BSD, MIT, IJG, Libpng, zlib (zstd: BSD-3-Clause option) | Yes |
| harfbuzz, fontconfig, pixman, libx11, libxcb, libxau, libxdmcp, libxext, libxft, libxrender, icu-libs, icu-data-en | MIT, X11, ICU | Yes |
| freetype | FTL or GPL-2.0-or-later: the FTL option applies | Yes |
| cairo, graphite2 | LGPL-2.1-or-later or MPL-1.1 | Yes |
| pango, glib, fribidi, libblkid, libmount | LGPL-2.1-or-later | Yes, loaded as shared libraries and unmodified |
| libgcc, libstdc++, libgomp | GPL-3.0 with the GCC Runtime Library Exception (Alpine lists GPL-2.0-or-later and LGPL-2.1-or-later) | Yes: the exception allows closed-source software to use them |

Tesseract itself links only tesseract, leptonica, tiff, libwebp (with libwebpmux and libsharpyuv), giflib, libjpeg-turbo, libpng, zstd, zlib, musl and the GCC runtime libraries (`ldd /usr/bin/tesseract`). The others come with Alpine's Tesseract package for its text rendering and are not loaded when it reads an image.

The base image (38 packages) carries the usual operating-system parts: musl (MIT), OpenSSL (Apache-2.0), SQLite (public domain), zlib, ncurses, tzdata, and also programs and libraries under GPL:
- **BusyBox, apk-tools, scanelf, alpine-baselayout** (GPL-2.0): separate programs, not linked to the app. The app and its health check never run them.
- **readline and gdbm** (GPL-3.0-or-later): used only by Python's interactive shell and by its `dbm.gnu` module, which the app never imports. A running container's app process has neither loaded (checked in `/proc/<pid>/maps`).

Shipping these unchanged alongside the app is aggregation, which the GPL allows; their source is available from Alpine. Any Python base image, Debian's included, has the same parts.

The image also holds the `uv` binary (MIT or Apache-2.0), used to install the locked dependencies while the image is built.

The first build stage, `node:24-slim`, only builds the web page. Node, npm and the frontend's development tools stay in that stage and are not in the image.

## Runtime: transitive dependencies

| Dependency | Version | Licence | Commercial use | Note |
|---|---|---|---|---|
| annotated-doc | 0.0.7 | MIT | Yes | |
| annotated-types | 0.8.0 | MIT | Yes | |
| anyio | 4.16.0 | MIT | Yes | |
| certifi | 2026.11.20 | MPL-2.0 | Yes, unmodified | Weak, file-level copyleft: shipping it unmodified in a closed-source product is allowed; changes to certifi's own files would have to be published |
| click | 8.5.1 | BSD-3-Clause | Yes | |
| h11 | 0.16.0 | MIT | Yes | |
| httpcore | 1.0.9 | BSD-3-Clause | Yes | |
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
| respx | BSD-3-Clause | Mocks httpx requests in the Drive client tests |
| pypdf | BSD-3-Clause | Builds password-protected PDFs in the extraction tests |
| pre-commit | MIT | Installed separately, not through `uv.lock` |
| vite, @vitejs/plugin-react | MIT | Development server and production build |
| typescript | Apache-2.0 | Type checking |
| @types/react, @types/react-dom | MIT | Type definitions for React, read only by the type checker |
| vitest, jsdom | MIT | Frontend tests, in a simulated browser page |
| @testing-library/react, @testing-library/user-event, @testing-library/jest-dom | MIT | Drive the interface in tests as a user would |
| eslint, @eslint/js, typescript-eslint, eslint-plugin-react-hooks, globals | MIT | Frontend linting |
| prettier | MIT | Frontend formatting |
| pip-licenses | MIT | CI only: checks the licence of every Python package the app ships against an allow-list |
| jq | MIT | CI only, already on GitHub's runners: checks the frontend's shipped packages against an allow-list |
| lightningcss (through vite) | MPL-2.0 | Processes the CSS during the build. Not shipped: only its output is, and MPL-2.0 does not extend to that output |
| caniuse-lite (through the build tools) | CC-BY-4.0 | Browser support data read during the build. Not shipped |

The frontend's development tools pull in about 230 packages in all. Apart from the two above, every one is MIT, ISC, Apache-2.0, BSD-2-Clause, BSD-3-Clause or BlueOak-1.0.0.

## Considered and rejected

| Dependency | Licence | Why it is not used |
|---|---|---|
| PyMuPDF / pymupdf4llm | AGPL-3.0 (or paid Artifex licence) | Network copyleft: a web app built on it must publish its full source to its users, which rules out closed-source commercial use without buying a licence. pypdfium2 covers the same needs (text layer, page rendering) under permissive licences |
| pytesseract | Apache-2.0 | Licence is fine, but not needed. Calling Tesseract directly passes the image through a pipe instead of temporary files, and keeps the command path injectable instead of a module-level global |
| pdfplumber | MIT | Licence is fine, but it is built on pdfminer.six and uses pypdfium2 itself to render pages, so it would add a second PDF parser on top of pypdfium2 for no gain here. Slower on large documents |
| `python:3.12-slim` (Debian) as the Docker base image | Tesseract's libtiff loads libjbig0, GPL-2.0-or-later | A GPL library loaded at runtime. The Alpine image has no JBIG, and is also smaller (414 MB instead of 544 MB) with the same results |

## External services

| Service | Terms | Note |
|---|---|---|
| Google Drive API v3 | [Google APIs Terms of Service](https://developers.google.com/terms) | Used read-only with an API key to list and download files from public folders |
