"""Skip conditions for tests that run the real Tesseract on images drawn in code.

They are skipped on a machine without Tesseract or a test font, but never in CI, which
installs both: there a missing tool fails the tests instead of hiding them.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import features

from app.services.extraction.tesseract import TESSERACT_COMMAND
from tests.image_factory import find_font

IN_CI = bool(os.environ.get("CI"))
# Tesseract loads its language packs from this folder when the variable is set.
TESSDATA_VARIABLE = "TESSDATA_PREFIX"
ENGLISH_PACK = "eng.traineddata"

requires_tesseract = pytest.mark.skipif(
    not IN_CI and (shutil.which(TESSERACT_COMMAND) is None or find_font() is None),
    reason="needs Tesseract and a test font (always run in CI)",
)
# Drawing Arabic needs text shaping (Raqm with FriBiDi): joined letters, right to left.
requires_text_shaping = pytest.mark.skipif(
    not IN_CI and not features.check("raqm"),
    reason="needs Pillow text shaping to draw Arabic (always run in CI)",
)


def installed_tessdata() -> Path:
    """The folder Tesseract loads its packs from, as the first line of --list-langs names it.

    Skips the test with Tesseract 4, whose header does not name the folder.
    """
    listing = subprocess.run(
        [TESSERACT_COMMAND, "--list-langs"], capture_output=True, check=True, text=True
    )
    header = listing.stdout.splitlines()[0]  # List of available languages in "<folder>" (3):
    _, quote, rest = header.partition('"')
    if not quote:
        pytest.skip("needs Tesseract 5, which names the folder of its language packs")
    return Path(rest.partition('"')[0])
