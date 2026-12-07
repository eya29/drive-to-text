"""List the PDFs and images of a public Google Drive folder."""

from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.api.schemas import ErrorResponse, FolderRequest
from app.services.drive.models import FolderListing
from app.services.drive.url_parser import parse_folder_url

router = APIRouter(tags=["folders"])


@router.post(
    "/folders",
    responses={
        400: {"model": ErrorResponse, "description": "Not a Drive folder link"},
        403: {"model": ErrorResponse, "description": "Google refused access to the folder"},
        404: {"model": ErrorResponse, "description": "Folder missing or not public"},
        422: {"model": ErrorResponse, "description": "The request could not be read"},
        429: {"model": ErrorResponse, "description": "Google Drive is limiting requests"},
        503: {"model": ErrorResponse, "description": "Google Drive can't be used right now"},
    },
)
async def list_folder(body: FolderRequest, services: ServicesDep) -> FolderListing:
    """List the PDFs, PNGs and JPEGs directly inside a public folder.

    POST rather than GET: the link, which can carry a resource key, stays out of URLs and
    therefore out of access logs.
    """
    return await services.drive.list_files(parse_folder_url(body.url))
