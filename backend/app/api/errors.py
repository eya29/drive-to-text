"""Turn service errors into HTTP answers: a status code and the error's message for the user.

Every service error already carries a message written for the end user, so the answer is
always `{"detail": "<that message>"}`. A request the API can't read (a missing field, an
unknown language, a body over its limits) gets the same shape: FastAPI's own answer puts a
list there, which a client showing `detail` as text could not display.
"""

import logging
import math
from http import HTTPStatus
from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.services.batch.errors import BatchError
from app.services.drive.client import RETRY_AFTER_HEADER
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
    UnexpectedDriveResponseError,
)

logger = logging.getLogger(__name__)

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
# The web page builds every request, so one it can't read comes from an outdated page.
INVALID_REQUEST_MESSAGE = (
    "The request could not be read ({problem}). Reload the page and try again."
)
# Retry-After is whole seconds. 0 would tell the browser to retry at once, into the same limit.
MIN_RETRY_AFTER_SECONDS = 1
# Google asks for seconds or minutes. A larger value is junk, and a huge one is infinite once
# parsed as a float, which math.ceil can't round.
MAX_RETRY_AFTER_SECONDS = 3600
# Where FastAPI says the request body is, before the field's own path.
BODY_LOCATION = "body"
# Pydantic's error type for a body that is not JSON at all. Its location is a character
# position, which names no field.
INVALID_JSON_ERROR = "json_invalid"


def status_for(error: Exception) -> HTTPStatus:
    for error_type, status in ERROR_STATUSES:
        if isinstance(error, error_type):
            return status
    return DEFAULT_STATUS


async def _error_response(_request: Request, error: Exception) -> JSONResponse:
    if isinstance(error, UnexpectedDriveResponseError):
        # The user is told to try again; the operator needs to know what Google sent.
        logger.warning("Unexpected answer from Google Drive: %s", error.detail)
    headers = {}
    if isinstance(error, RetryableDriveError) and error.retry_after_seconds is not None:
        # Passes Google's own wait time on, so the browser knows when to try again.
        headers[RETRY_AFTER_HEADER] = str(retry_after_header(error.retry_after_seconds))
    return JSONResponse(
        status_code=status_for(error), content={"detail": str(error)}, headers=headers
    )


def retry_after_header(seconds: float) -> int:
    """Whole seconds to wait, rounded up: waiting a little longer is safe, shorter is not."""
    capped = min(seconds, MAX_RETRY_AFTER_SECONDS)
    return max(math.ceil(capped), MIN_RETRY_AFTER_SECONDS)


async def _invalid_request_response(_request: Request, error: Exception) -> JSONResponse:
    # Registered for RequestValidationError only; Starlette types every handler as Exception.
    problem = describe_first_problem(cast(RequestValidationError, error))
    return JSONResponse(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        content={"detail": INVALID_REQUEST_MESSAGE.format(problem=problem)},
    )


def describe_first_problem(error: RequestValidationError) -> str:
    """The first problem as `field: what is wrong`, for example `languages.0: Input should be ...`.

    Pydantic's messages name the rule that failed, never the value sent, so nothing the client
    wrote is echoed back.
    """
    problem = error.errors()[0]
    if problem["type"] == INVALID_JSON_ERROR:
        return "the body is not valid JSON"
    path = ".".join(str(part) for part in problem["loc"] if part != BODY_LOCATION)
    return f"{path}: {problem['msg']}" if path else str(problem["msg"])


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DriveError, _error_response)
    app.add_exception_handler(BatchError, _error_response)
    app.add_exception_handler(RequestValidationError, _invalid_request_response)
