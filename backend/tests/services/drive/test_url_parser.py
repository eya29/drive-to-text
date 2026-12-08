"""Parsing a Drive folder link: accepted forms, the resource key, messages for bad links."""

from urllib.parse import urlencode

import pytest

from app.services.drive.errors import (
    DriveError,
    EmptyDriveUrlError,
    GoogleDocsLinkError,
    InvalidFolderIdError,
    InvalidResourceKeyError,
    NoFolderInLinkError,
    NotADriveLinkError,
    NotAFolderError,
)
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
    ("url", "error_type"),
    [
        ("", EmptyDriveUrlError),
        ("   ", EmptyDriveUrlError),
        (f"https://example.com/drive/folders/{FOLDER_ID}", NotADriveLinkError),
        (f"https://drive.google.com.evil.com/drive/folders/{FOLDER_ID}", NotADriveLinkError),
        (f"ftp://drive.google.com/drive/folders/{FOLDER_ID}", NotADriveLinkError),
        (f"https://drive.google.com/file/d/{FOLDER_ID}/view", NotAFolderError),
        (f"https://drive.google.com/file/d/{FOLDER_ID}/view?usp=sharing", NotAFolderError),
        (f"https://docs.google.com/document/d/{FOLDER_ID}/edit", GoogleDocsLinkError),
        (f"https://docs.google.com/spreadsheets/d/{FOLDER_ID}/edit", GoogleDocsLinkError),
        (f"https://docs.google.com/presentation/d/{FOLDER_ID}/edit", GoogleDocsLinkError),
        (f"docs.google.com/document/d/{FOLDER_ID}", GoogleDocsLinkError),
        ("https://drive.google.com/drive/my-drive", NoFolderInLinkError),
        ("https://drive.google.com/drive/folders/", NoFolderInLinkError),
        ("https://drive.google.com/drive/folders/abc", InvalidFolderIdError),
        ("https://drive.google.com/drive/folders/abc'def%20or%201=1xx", InvalidFolderIdError),
    ],
)
def test_rejects_each_kind_of_bad_link_with_its_own_error(
    url: str, error_type: type[DriveError]
) -> None:
    with pytest.raises(error_type):
        parse_folder_url(url)


@pytest.mark.parametrize(
    "resource_key",
    [
        pytest.param("0-abc,1OtherFolderId0000/0-xyz", id="adds-a-pair"),
        pytest.param("0-abc/def", id="slash"),
        pytest.param("0-abc\nX-Injected: 1", id="line-break"),
        pytest.param("k" * 101, id="too-long"),
    ],
)
def test_rejects_a_resource_key_that_could_change_the_header(resource_key: str) -> None:
    query = urlencode({"resourcekey": resource_key})
    url = f"https://drive.google.com/drive/folders/{FOLDER_ID}?{query}"

    with pytest.raises(InvalidResourceKeyError, match="resource key"):
        parse_folder_url(url)
