"""OCR with Tesseract (Apache-2.0), run as a separate process.

Tesseract is called directly rather than through a wrapper library: the image goes in
through stdin and the result comes back on stdout, so no temporary files are written, and
the command and process runner are injected instead of set as global state.

Tesseract is asked for its word table (TSV) rather than plain text: it gives the confidence
of every word, which tells text read with the wrong languages from good text, and the
text is rebuilt from it line by line, as Tesseract's own plain text output does.
"""

import csv
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from io import BytesIO, StringIO

from PIL import Image

from app.services.extraction.errors import OcrFailedError, OcrTimeoutError, OcrUnavailableError
from app.services.extraction.ocr import OcrLanguage, RecognisedText
from app.services.extraction.text import normalise_text

TESSERACT_COMMAND = "tesseract"
DEFAULT_TIMEOUT_SECONDS = 60.0
# Tesseract's syntax for several languages: "fra+eng".
LANGUAGE_SEPARATOR = "+"
# Special file names: read the image from stdin, write the result to stdout.
STDIN, STDOUT = "stdin", "stdout"
# Output the word table: one row per page, block, paragraph, line and word.
TSV_CONFIG = "tsv"
# The rows that hold a word; the others only give the layout.
WORD_LEVEL = "5"
WORD_SEPARATOR = " "
LINE_SEPARATOR = "\n"
# Tesseract's plain text output leaves a blank line between blocks of text.
BLOCK_SEPARATOR = "\n\n"
# Prints a header line, then one installed language pack per line.
LIST_LANGUAGES_OPTION = "--list-langs"
# The image only travels through a pipe: the fastest compression is the best one.
PNG_COMPRESS_LEVEL = 1
# Tesseract starts one OpenMP thread per CPU core for each image. Images are recognised
# several at a time, so those threads would fight over the same cores and slow every job.
SINGLE_THREAD_ENV = {"OMP_THREAD_LIMIT": "1"}
# Printed once for each language pack Tesseract can't load. When other requested languages
# do load, it carries on without the missing ones and still exits with 0.
MISSING_LANGUAGE_PATTERN = re.compile(rb"Failed loading language '([^']+)'")

CommandRunner = Callable[[Sequence[str], bytes, float], subprocess.CompletedProcess[bytes]]


def run_command(
    args: Sequence[str], stdin: bytes, timeout_seconds: float
) -> subprocess.CompletedProcess[bytes]:
    """Run a command with stdin, capture its output, kill it after the timeout."""
    return subprocess.run(
        args,
        input=stdin,
        capture_output=True,
        timeout=timeout_seconds,
        check=False,
        env={**os.environ, **SINGLE_THREAD_ENV},
    )


class TesseractOcrEngine:
    """OcrEngine that runs the Tesseract command-line program, one process per image."""

    def __init__(
        self,
        *,
        command: str = TESSERACT_COMMAND,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        run: CommandRunner = run_command,
    ) -> None:
        self._command = command
        self._timeout_seconds = timeout_seconds
        self._run_command = run

    def recognise(self, image: Image.Image, languages: Sequence[OcrLanguage]) -> RecognisedText:
        if not languages:
            raise ValueError("at least one OCR language is required")
        # dict.fromkeys drops repeated languages and keeps the order: Tesseract favours the first.
        language_list = LANGUAGE_SEPARATOR.join(dict.fromkeys(languages))
        result = self._run(
            [self._command, STDIN, STDOUT, "-l", language_list, TSV_CONFIG], _to_png(image)
        )
        # Checked even on success: text read without one of the requested languages (Arabic
        # read as French, say) is garbage that would otherwise be reported as done.
        missing = [_decode(name) for name in MISSING_LANGUAGE_PATTERN.findall(result.stderr)]
        if missing:
            raise _missing_languages_error(missing)
        if result.returncode != 0:
            raise OcrFailedError(_decode(result.stderr))
        return _read_word_table(_decode(result.stdout))

    def check_languages(self, languages: Sequence[OcrLanguage]) -> None:
        """Raise OcrUnavailableError unless Tesseract runs and has every language pack.

        Meant for startup and health checks, so a missing pack is reported before any file
        fails because of it.
        """
        result = self._run([self._command, LIST_LANGUAGES_OPTION], b"")
        if result.returncode != 0:
            raise OcrUnavailableError("Tesseract could not list its language packs")
        installed = {line.strip() for line in _decode(result.stdout).splitlines()[1:]}
        missing = [language for language in dict.fromkeys(languages) if language not in installed]
        if missing:
            raise _missing_languages_error(missing)

    def _run(self, args: Sequence[str], stdin: bytes) -> subprocess.CompletedProcess[bytes]:
        try:
            return self._run_command(args, stdin, self._timeout_seconds)
        except FileNotFoundError as error:
            raise OcrUnavailableError("Tesseract is not installed") from error
        except OSError as error:  # found but can't be started (permissions, broken install)
            raise OcrUnavailableError("Tesseract could not be started") from error
        except subprocess.TimeoutExpired as error:
            raise OcrTimeoutError(self._timeout_seconds) from error


@dataclass(frozen=True)
class _Word:
    line: tuple[str, str, str, str]  # page, block, paragraph and line numbers
    text: str
    confidence: float


def _read_word_table(tsv: str) -> RecognisedText:
    """Rebuild the text from Tesseract's word table, with the mean confidence of its words."""
    words = list(_words(tsv))
    if not words:
        return RecognisedText(text="")
    confidence = sum(word.confidence for word in words) / len(words)
    return RecognisedText(text=normalise_text(_join_lines(words)), confidence=confidence)


def _words(tsv: str) -> Iterable[_Word]:
    # QUOTE_NONE: a quote mark in the text is a character read on the page, not CSV quoting.
    for row in csv.DictReader(StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") == WORD_LEVEL and text:
            line = (row["page_num"], row["block_num"], row["par_num"], row["line_num"])
            yield _Word(line=line, text=text, confidence=float(row["conf"]))


def _join_lines(words: Sequence[_Word]) -> str:
    lines: dict[tuple[str, str, str, str], list[str]] = {}
    for word in words:
        lines.setdefault(word.line, []).append(word.text)
    parts: list[str] = []
    previous: tuple[str, str, str, str] | None = None
    for line, line_words in lines.items():
        if previous is not None:
            same_block = line[:2] == previous[:2]
            parts.append(LINE_SEPARATOR if same_block else BLOCK_SEPARATOR)
        parts.append(WORD_SEPARATOR.join(line_words))
        previous = line
    return "".join(parts)


def _missing_languages_error(names: Sequence[str]) -> OcrUnavailableError:
    return OcrUnavailableError(f"the language data for {', '.join(names)} is missing")


def _to_png(image: Image.Image) -> bytes:
    output = BytesIO()
    image.save(output, "PNG", compress_level=PNG_COMPRESS_LEVEL)
    return output.getvalue()


def _decode(output: bytes) -> str:
    # Tesseract writes UTF-8. A stray invalid byte must not turn a result into a crash.
    return output.decode("utf-8", errors="replace")
