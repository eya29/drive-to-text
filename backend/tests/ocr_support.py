"""Skip conditions for tests that run the real Tesseract on images drawn in code.

They are skipped on a machine without Tesseract or a test font, but never in CI, which
installs both: there a missing tool fails the tests instead of hiding them.
"""

import os
import shutil

import pytest
from PIL import features

from app.services.extraction.tesseract import TESSERACT_COMMAND
from tests.image_factory import find_font

IN_CI = bool(os.environ.get("CI"))

requires_tesseract = pytest.mark.skipif(
    not IN_CI and (shutil.which(TESSERACT_COMMAND) is None or find_font() is None),
    reason="needs Tesseract and a test font (always run in CI)",
)
# Drawing Arabic needs text shaping (Raqm with FriBiDi): joined letters, right to left.
requires_text_shaping = pytest.mark.skipif(
    not IN_CI and not features.check("raqm"),
    reason="needs Pillow text shaping to draw Arabic (always run in CI)",
)
