"""Read-only client for public Google Drive folders (Drive API v3, API key, no OAuth).

The API key travels in the X-Goog-Api-Key header rather than the ?key= query parameter,
so it never appears in request URLs and therefore never in logs.
"""

import asyncio
import random
from collections.abc import Awaitable, Callable

import httpx
from pydantic import BaseModel, ValidationError

from app.services.drive.errors import (
    DriveAccessDeniedError,
    DriveConfigurationError,
    DriveError,
    DriveQuotaExceededError,
    DriveRateLimitedError,
    DriveUnavailableError,
    FileNotAccessibleError,
    FileTooLargeError,
    FolderNotAccessibleError,
    InvalidFileIdError,
    InvalidFolderIdError,
    NotAFolderError,
    RetryableDriveError,
    UnexpectedDriveResponseError,
    UnsupportedFileTypeError,
)
from app.services.drive.models import DriveFile, DriveFolder, FolderListing, SupportedMimeType
from app.services.drive.url_parser import DRIVE_ID_PATTERN, FolderRef, check_resource_key

DRIVE_API_URL = "https://www.googleapis.com/drive/v3"
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
ITEM_FIELDS = "id,name,mimeType,size,resourceKey"
# A folder or file in the trash still answers files.get, so single-item lookups ask for the
# flag. Listings don't need it: their query already excludes trashed items.
METADATA_FIELDS = f"{ITEM_FIELDS},trashed"
PAGE_SIZE = 1000  # Maximum allowed by the Drive API.
MAX_PAGES = 50  # 50,000 files: far beyond a POC folder, but stops a runaway pagination loop.

# Long enough for a slow page of a large listing, short enough that a stuck request fails.
DEFAULT_REQUEST_TIMEOUT_SECONDS = 30.0
# Drive files can be gigabytes; a POC reads documents and photos, which stay well under this.
DEFAULT_MAX_FILE_SIZE_MB = 25

# Retries apply to rate limits, 5xx answers and network failures: errors that usually go away.
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 0.5
MAX_RETRY_DELAY_SECONDS = 10.0

API_KEY_HEADER = "X-Goog-Api-Key"
RESOURCE_KEYS_HEADER = "X-Goog-Drive-Resource-Keys"
RETRY_AFTER_HEADER = "Retry-After"
# Google answers a missing or malformed key with a plain 400 whose only clue is its message.
API_KEY_MESSAGE_HINT = "api key"

# Reasons Google puts in error responses (both the legacy `errors[].reason` and the newer
# `details[].reason` formats), grouped by what the user or operator should do about them.
CONFIGURATION_REASONS = frozenset(
    {
        "keyInvalid",
        "keyExpired",
        "accessNotConfigured",
        "ipRefererBlocked",
        "API_KEY_INVALID",
        "API_KEY_SERVICE_BLOCKED",
        "API_KEY_HTTP_REFERRER_BLOCKED",
        "API_KEY_IP_ADDRESS_BLOCKED",
        "SERVICE_DISABLED",
    }
)
RATE_LIMIT_REASONS = frozenset(
    {"userRateLimitExceeded", "rateLimitExceeded", "RATE_LIMIT_EXCEEDED"}
)
# Daily quotas: the API key's, or the download quota of a much-downloaded file.
QUOTA_REASONS = frozenset(
    {"dailyLimitExceeded", "dailyLimitExceededUnreg", "downloadQuotaExceeded"}
)


class _ApiItem(BaseModel):
    """One file as the Drive API returns it. Only the fields we request, all optional."""

    id: str
    name: str = ""
    mimeType: str = ""
    size: int | None = None  # Sent as a string; absent for Google Docs and folders.
    resourceKey: str | None = None
    trashed: bool = False


class _ApiFileList(BaseModel):
    files: list[_ApiItem] = []
    nextPageToken: str | None = None


class DriveClient:
    """Lists public folders and fetches their files.

    The httpx client is injected and owned by the caller (the app lifespan in production,
    a mocked transport in tests), so connections are pooled and closed in one place.
    """

    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        *,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._http = http
        self._api_key = api_key
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep

    async def list_files(self, folder: FolderRef) -> FolderListing:
        """List the PDFs and images directly inside a public folder (not recursive)."""
        # parse_folder_url already checks the ID, but a FolderRef can be built from any string:
        # check again, because the ID goes into the URL path and into the search query.
        _check_id(folder.folder_id, InvalidFolderIdError)
        check_resource_key(folder.resource_key)
        metadata = await self._get_item(
            folder.folder_id,
            resource_key=folder.resource_key,
            not_found_error=FolderNotAccessibleError(),
        )
        if metadata.mimeType != FOLDER_MIME_TYPE:
            raise NotAFolderError()

        files: list[DriveFile] = []
        skipped_count = 0
        page_token: str | None = None
        for _ in range(MAX_PAGES):
            page = await self._list_page(folder, page_token)
            for item in page.files:
                drive_file = _to_supported_file(item)
                if drive_file is None:
                    skipped_count += 1
                else:
                    files.append(drive_file)
            page_token = page.nextPageToken
            if not page_token:
                break
        else:
            raise UnexpectedDriveResponseError("folder listing did not end")

        return FolderListing(
            folder=DriveFolder(id=metadata.id, name=metadata.name),
            files=files,
            skipped_count=skipped_count,
        )

    async def get_file(self, file_id: str, *, resource_key: str | None = None) -> DriveFile:
        """Fetch one file's metadata straight from Drive.

        Used before processing so that the file type and size come from Drive itself, never
        from what a browser sent. Raises if the file is missing, private or not a PDF/image.
        """
        _check_id(file_id)
        check_resource_key(resource_key)
        item = await self._get_item(
            file_id, resource_key=resource_key, not_found_error=FileNotAccessibleError()
        )
        drive_file = _to_supported_file(item)
        if drive_file is None:
            raise UnsupportedFileTypeError(item.name or file_id)
        return drive_file

    async def download(self, file: DriveFile, *, max_bytes: int) -> bytes:
        """Download a file's content, refusing anything larger than max_bytes.

        The size is checked twice: against the metadata before any download, and against the
        bytes actually received, because metadata can be stale.
        """
        _check_id(file.id)
        check_resource_key(file.resource_key)
        if file.size_bytes > max_bytes:
            raise FileTooLargeError(max_bytes, file.size_bytes)
        return await self._with_retries(lambda: self._download_once(file, max_bytes))

    async def _download_once(self, file: DriveFile, max_bytes: int) -> bytes:
        async with self._http.stream(
            "GET",
            f"{DRIVE_API_URL}/files/{file.id}",
            params={"alt": "media", "supportsAllDrives": "true"},
            headers=self._headers({file.id: file.resource_key}),
        ) as response:
            if not response.is_success:
                await response.aread()
                raise _error_for(response, FileNotAccessibleError())
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise FileTooLargeError(max_bytes)
            return bytes(content)

    async def _get_item(
        self, item_id: str, *, resource_key: str | None, not_found_error: DriveError
    ) -> _ApiItem:
        item = await self._get_json(
            f"/files/{item_id}",
            _ApiItem,
            params={"fields": METADATA_FIELDS, "supportsAllDrives": "true"},
            resource_keys={item_id: resource_key},
            not_found_error=not_found_error,
        )
        # For the user, a trashed item is gone: a trashed folder would otherwise list as empty.
        if item.trashed:
            raise not_found_error
        return item

    async def _list_page(self, folder: FolderRef, page_token: str | None) -> _ApiFileList:
        params = {
            # Safe to interpolate: folder IDs are validated against a strict pattern on parsing.
            "q": f"'{folder.folder_id}' in parents and trashed = false",
            "fields": f"nextPageToken,files({ITEM_FIELDS})",
            "pageSize": str(PAGE_SIZE),
            "orderBy": "name_natural",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token:
            params["pageToken"] = page_token
        return await self._get_json(
            "/files",
            _ApiFileList,
            params=params,
            resource_keys={folder.folder_id: folder.resource_key},
            not_found_error=FolderNotAccessibleError(),
        )

    async def _get_json[ModelT: BaseModel](
        self,
        path: str,
        model: type[ModelT],
        *,
        params: dict[str, str],
        resource_keys: dict[str, str | None],
        not_found_error: DriveError,
    ) -> ModelT:
        async def attempt() -> ModelT:
            response = await self._http.get(
                f"{DRIVE_API_URL}{path}", params=params, headers=self._headers(resource_keys)
            )
            if not response.is_success:
                raise _error_for(response, not_found_error)
            return _parse(model, response)

        return await self._with_retries(attempt)

    def _headers(self, resource_keys: dict[str, str | None]) -> dict[str, str]:
        headers = {API_KEY_HEADER: self._api_key}
        resource_keys_value = ",".join(
            f"{item_id}/{key}" for item_id, key in resource_keys.items() if key
        )
        if resource_keys_value:
            headers[RESOURCE_KEYS_HEADER] = resource_keys_value
        return headers

    async def _with_retries[ResultT](self, operation: Callable[[], Awaitable[ResultT]]) -> ResultT:
        """Run operation, retrying transient failures with exponential backoff and jitter."""
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await operation()
            except httpx.TransportError as transport_error:
                error: RetryableDriveError = DriveUnavailableError()
                error.__cause__ = transport_error
            except RetryableDriveError as retryable_error:
                error = retryable_error

            if attempt == self._max_attempts:
                raise error
            await self._sleep(self._retry_delay(attempt, error.retry_after_seconds))

        raise AssertionError("unreachable: the last attempt always returns or raises")

    def _retry_delay(self, attempt: int, retry_after_seconds: float | None) -> float:
        """Exponential backoff with jitter, or the server's Retry-After when it sends one."""
        if retry_after_seconds is not None:
            return min(retry_after_seconds, MAX_RETRY_DELAY_SECONDS)
        exponential: float = self._backoff_seconds * 2.0 ** (attempt - 1)
        jitter = random.uniform(0, self._backoff_seconds)
        return min(exponential + jitter, MAX_RETRY_DELAY_SECONDS)


def _check_id(item_id: str, error_type: type[DriveError] = InvalidFileIdError) -> None:
    # IDs end up in URL paths: an unchecked value such as "../about" would reach another endpoint.
    if not DRIVE_ID_PATTERN.fullmatch(item_id):
        raise error_type()


def _to_supported_file(item: _ApiItem) -> DriveFile | None:
    try:
        mime_type = SupportedMimeType(item.mimeType)
    except ValueError:
        return None
    if item.size is None:
        return None
    return DriveFile(
        id=item.id,
        name=item.name,
        mime_type=mime_type,
        size_bytes=item.size,
        resource_key=item.resourceKey,
    )


def _parse[ModelT: BaseModel](model: type[ModelT], response: httpx.Response) -> ModelT:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        raise UnexpectedDriveResponseError("invalid JSON body") from error


def _error_for(response: httpx.Response, not_found_error: DriveError) -> DriveError:
    status = response.status_code
    reasons, message = _error_details(response)
    retry_after = _retry_after_seconds(response)

    if status == httpx.codes.TOO_MANY_REQUESTS or reasons & RATE_LIMIT_REASONS:
        return DriveRateLimitedError(retry_after)
    if reasons & QUOTA_REASONS:
        return DriveQuotaExceededError()
    if reasons & CONFIGURATION_REASONS or status == httpx.codes.UNAUTHORIZED:
        return DriveConfigurationError()
    if status == httpx.codes.BAD_REQUEST and API_KEY_MESSAGE_HINT in message.lower():
        return DriveConfigurationError()
    if status == httpx.codes.NOT_FOUND:
        return not_found_error
    if status == httpx.codes.FORBIDDEN:
        return DriveAccessDeniedError()
    if status >= httpx.codes.INTERNAL_SERVER_ERROR:
        return DriveUnavailableError(retry_after)
    return UnexpectedDriveResponseError(f"HTTP {status}")


def _error_details(response: httpx.Response) -> tuple[set[str], str]:
    """Pull the machine-readable reasons and the message out of a Google error body."""
    try:
        body: object = response.json()
    except ValueError:
        return set(), ""
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return set(), ""

    reasons: set[str] = set()
    for entry in [*error.get("errors", []), *error.get("details", [])]:
        if isinstance(entry, dict) and isinstance(entry.get("reason"), str):
            reasons.add(entry["reason"])
    message = error.get("message")
    return reasons, message if isinstance(message, str) else ""


def _retry_after_seconds(response: httpx.Response) -> float | None:
    # Only the delay-in-seconds form is used; the HTTP-date form falls back to normal backoff.
    value = response.headers.get(RETRY_AFTER_HEADER, "")
    return float(value) if value.isdigit() else None
