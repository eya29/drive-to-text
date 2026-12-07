"""Turn service errors into HTTP answers: a status code and the error's message for the user.

Every service error already carries a message written for the end user, so the answer is
always `{"detail": "<that message>"}`, the same shape FastAPI uses for its own errors.
"""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.services.batch.errors import BatchError
from app.services.drive.errors import (
    DriveAccessDeniedError,
    DriveConfigurationError,
    DriveError,
    DriveQuotaExceededError,
    DriveRateLimitedError,
    DriveUnavailableError,
    FileNotAccessibleError,
    FolderNotAccessibleError,
    InvalidDriveUrlError,
    NotAFolderError,
    RetryableDriveError,
)

# First match wins. Errors the user can fix are 4xx; problems on the server's side or
# Google's are 5xx.
ERROR_STATUSES: tuple[tuple[type[Exception], HTTPStatus], ...] = (
    (InvalidDriveUrlError, HTTPStatus.BAD_REQUEST),
    (NotAFolderError, HTTPStatus.BAD_REQUEST),
    (FolderNotAccessibleError, HTTPStatus.NOT_FOUND),
    (FileNotAccessibleError, HTTPStatus.NOT_FOUND),
    (DriveAccessDeniedError, HTTPStatus.FORBIDDEN),
    (DriveRateLimitedError, HTTPStatus.TOO_MANY_REQUESTS),
    # The server's API key is wrong: nothing the user can do, so not a 4xx.
    (DriveConfigurationError, HTTPStatus.SERVICE_UNAVAILABLE),
    (DriveQuotaExceededError, HTTPStatus.SERVICE_UNAVAILABLE),
    (DriveUnavailableError, HTTPStatus.SERVICE_UNAVAILABLE),
    (BatchError, HTTPStatus.BAD_REQUEST),
)
# Any other Drive error is an answer from Google the app did not expect.
DEFAULT_STATUS = HTTPStatus.BAD_GATEWAY


def status_for(error: Exception) -> HTTPStatus:
    for error_type, status in ERROR_STATUSES:
        if isinstance(error, error_type):
            return status
    return DEFAULT_STATUS


async def _error_response(_request: Request, error: Exception) -> JSONResponse:
    headers = {}
    if isinstance(error, RetryableDriveError) and error.retry_after_seconds is not None:
        # Passes Google's own wait time on, so the browser knows when to try again.
        headers["Retry-After"] = str(round(error.retry_after_seconds))
    return JSONResponse(
        status_code=status_for(error), content={"detail": str(error)}, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DriveError, _error_response)
    app.add_exception_handler(BatchError, _error_response)
