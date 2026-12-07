"""Clean extracted text for display, whichever extractor produced it (PDF text layer or OCR)."""

# PDFium replaces a hyphen at the end of a line, and the line break after it, with a marker:
# U+FFFE from get_text_range, U+0002 from older text APIs. The hyphen and line break are put
# back, so the text reads as it is printed.
LINE_END_HYPHEN_MARKERS = ("\ufffe", "\x02")
LINE_END_HYPHEN = "-\n"
# Control characters carry no text (Tesseract ends each page with a form feed, for example).
# Tab and line feed are kept; carriage returns are turned into line feeds before this table
# is applied.
CONTROL_CHARACTERS = dict.fromkeys([*range(0x00, 0x09), *range(0x0B, 0x20), 0x7F])
# Word draws its list bullets with the Symbol and Wingdings fonts, whose characters PDFium
# reports in the Unicode private use area: they show as blanks or boxes. Word's two most
# common bullets are turned back into real ones.
SYMBOL_FONT_BULLETS = {
    0xF0B7: "•",  # Symbol 0xB7: the default round bullet
    0xF0A7: "▪",  # Wingdings 0xA7: the default square bullet of nested lists
}
CHARACTER_TABLE = CONTROL_CHARACTERS | SYMBOL_FONT_BULLETS


def normalise_text(text: str) -> str:
    """Clean raw extracted text for display.

    Unifies line endings, restores hyphens at line ends, removes control characters and
    trailing spaces, and turns symbol-font bullets into real bullets.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for marker in LINE_END_HYPHEN_MARKERS:
        text = text.replace(marker, LINE_END_HYPHEN)
    text = text.translate(CHARACTER_TABLE)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()
