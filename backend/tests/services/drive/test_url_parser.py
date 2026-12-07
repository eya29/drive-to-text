"""Parsing a Drive folder link: accepted forms, the resource key, messages for bad links."""

import pytest

from app.services.drive.errors import InvalidDriveUrlError
from app.services.drive.url_parser import FolderRef, parse_folder_url

FOLDER_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


@pytest.mark.parametrize(
    "url",
    [
        f"https://drive.google.com/drive/folders/{FOLDER_ID}",
        f"https://drive.google.com/drive/folders/{FOLDER_ID}?usp=sharing",
        f"https://drive.google.com/drive/folders/{FOLDER_ID}/",
        f"https://drive.google.com/drive/u/0/folders/{FOLDER_ID}",
        f"https://drive.google.com/drive/u/2/folders/{FOLDER_ID}?usp=drive_link",
        f"https://drive.google.com/drive/mobile/folders/{FOLDER_ID}",
        f"https://drive.google.com/open?id={FOLDER_ID}",
        f"http://drive.google.com/drive/folders/{FOLDER_ID}",
        f"drive.google.com/drive/folders/{FOLDER_ID}",
        f"  https://drive.google.com/drive/folders/{FOLDER_ID}  \n",
        f"https://DRIVE.GOOGLE.COM/drive/folders/{FOLDER_ID}",
    ],
)
def test_accepts_folder_link_variants(url: str) -> None:
    assert parse_folder_url(url) == FolderRef(folder_id=FOLDER_ID)


def test_keeps_resource_key() -> None:
    url = f"https://drive.google.com/drive/folders/{FOLDER_ID}?resourcekey=0-abcDEF123&usp=sharing"

    assert parse_folder_url(url) == FolderRef(folder_id=FOLDER_ID, resource_key="0-abcDEF123")


@pytest.mark.parametrize(
    ("url", "expected_message"),
    [
        ("", "Paste the link"),
        ("   ", "Paste the link"),
        (f"https://example.com/drive/folders/{FOLDER_ID}", "not a Google Drive folder link"),
        (f"https://drive.google.com.evil.com/drive/folders/{FOLDER_ID}", "not a Google Drive"),
        (f"ftp://drive.google.com/drive/folders/{FOLDER_ID}", "not a Google Drive"),
        (f"https://drive.google.com/file/d/{FOLDER_ID}/view", "file, not a folder"),
        (f"https://drive.google.com/file/d/{FOLDER_ID}/view?usp=sharing", "file, not a folder"),
        (f"https://docs.google.com/document/d/{FOLDER_ID}/edit", "Docs, Sheets or Slides file"),
        (f"https://docs.google.com/spreadsheets/d/{FOLDER_ID}/edit", "Docs, Sheets or Slides"),
        (f"https://docs.google.com/presentation/d/{FOLDER_ID}/edit", "Docs, Sheets or Slides"),
        (f"docs.google.com/document/d/{FOLDER_ID}", "Docs, Sheets or Slides file"),
        ("https://drive.google.com/drive/my-drive", "No folder found"),
        ("https://drive.google.com/drive/folders/", "No folder found"),
        ("https://drive.google.com/drive/folders/abc", "looks incomplete"),
        ("https://drive.google.com/drive/folders/abc'def%20or%201=1xx", "looks incomplete"),
    ],
)
def test_rejects_invalid_links_with_actionable_message(url: str, expected_message: str) -> None:
    with pytest.raises(InvalidDriveUrlError, match=expected_message):
        parse_folder_url(url)
