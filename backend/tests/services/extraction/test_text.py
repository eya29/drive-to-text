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
