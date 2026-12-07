"""Cleaning extracted text: line endings, hyphens, control characters and bullets."""

import pytest

from app.services.extraction.text import normalise_text


def test_normalise_text_unifies_line_endings_and_trims() -> None:
    raw = "  Title  \r\nLine one   \rLine\x00 two\n\n"

    assert normalise_text(raw) == "Title\nLine one\nLine two"


@pytest.mark.parametrize("marker", ["\ufffe", "\x02"])
def test_normalise_text_restores_line_end_hyphen(marker: str) -> None:
    assert normalise_text(f"docu{marker}ment") == "docu-\nment"


def test_normalise_text_removes_control_characters_but_keeps_tabs() -> None:
    assert normalise_text("Name\tValue\x07\x1b\x7f\x0c") == "Name\tValue"


@pytest.mark.parametrize(
    ("symbol_font_bullet", "bullet"),
    [(0xF0B7, "•"), (0xF0A7, "▪")],
)
def test_normalise_text_turns_symbol_font_bullets_into_real_bullets(
    symbol_font_bullet: int, bullet: str
) -> None:
    raw = f"{chr(symbol_font_bullet)} Fact(N)\n{chr(symbol_font_bullet)} Puissance(X, Y)"

    assert normalise_text(raw) == f"{bullet} Fact(N)\n{bullet} Puissance(X, Y)"


def test_normalise_text_keeps_other_private_use_characters() -> None:
    # Their meaning depends on the font; guessing would be worse than leaving them.
    assert normalise_text(chr(0xF0D8)) == chr(0xF0D8)
