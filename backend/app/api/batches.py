"""Process the selected files as one batch, streaming each file's status as it changes."""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.api.dependencies import ServicesDep
from app.api.schemas import BatchExport, BatchRequest, ErrorResponse, FileResult
from app.services.batch.models import FileRequest, FileUpdate
from app.services.batch.progress import BatchProgress
from app.services.extraction.ocr import OcrLanguage

router = APIRouter(tags=["batches"])


class BatchEvent(StrEnum):
    FILE = "file"  # a file's status changed
    COMPLETE = "complete"  # every file is done or failed: the export


# Errors are JSON, not events. Given as a model, FastAPI would document them with the
# route's own media type, text/event-stream.
JSON_ERROR = {
    "application/json": {"schema": {"$ref": f"#/components/schemas/{ErrorResponse.__name__}"}}
}


@dataclass(frozen=True)
class StartedBatch:
    languages: tuple[OcrLanguage, ...]
    updates: AsyncGenerator[FileUpdate]


async def start_batch(body: BatchRequest, services: ServicesDep) -> StartedBatch:
    """Check the selection before the response starts.

    A dependency runs before the stream opens, so a refused batch (no file, a malformed ID,
    too many files, no language) gets a normal error answer instead of a broken stream.
    """
    files = [FileRequest(id=file.id, resource_key=file.resource_key) for file in body.files]
    return StartedBatch(tuple(body.languages), services.batches.run(files, body.languages))


@router.post(
    "/batches",
    response_class=EventSourceResponse,
    responses={
        400: {"description": "The batch can't start", "content": JSON_ERROR},
        422: {"description": "The request could not be read", "content": JSON_ERROR},
    },
)
async def stream_batch(
    batch: Annotated[StartedBatch, Depends(start_batch)], services: ServicesDep
) -> AsyncIterator[ServerSentEvent]:
    """Process the selected files, streaming server-sent events.

    - `file`: a FileResult each time a file's status changes: pending for every file first,
      then processing, then done (with its text) or failed (with a message for the user).
    - `complete`: once every file is done or failed, a BatchExport: the JSON export.

    Comment lines keep the connection alive while a long file is read. When the client
    disconnects, the files not yet started are cancelled.
    """
    progress = BatchProgress()
    # aclosing: stopping this stream early (the client left) also stops the batch.
    async with aclosing(batch.updates) as updates:
        async for update in updates:
            progress.record(update)
            yield ServerSentEvent(event=BatchEvent.FILE, data=FileResult.from_update(update))
    export = BatchExport.from_progress(progress, batch.languages, services.clock())
    yield ServerSentEvent(event=BatchEvent.COMPLETE, data=export)
