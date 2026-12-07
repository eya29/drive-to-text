"""What the API receives and sends that is not a service model as it is."""

from pydantic import BaseModel, ConfigDict, Field

# Longer than any real Drive folder link, short enough to refuse junk before parsing it.
MAX_URL_LENGTH = 2048


class ErrorResponse(BaseModel):
    """Every error answer: a message written for the user."""

    detail: str


class FolderRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    url: str = Field(
        max_length=MAX_URL_LENGTH, examples=["https://drive.google.com/drive/folders/1AbC"]
    )
