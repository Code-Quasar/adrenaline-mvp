"""Brief building blocks shared by every model compiler."""

import hashlib
import mimetypes
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from adrenaline.foundation.google.interactions import ImageInput

Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


class FrozenBrief(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BriefRejectedError(ValueError):
    """The brief asks for something the model cannot do."""


def image_input(role: Literal["first_frame", "reference"], path: Path) -> ImageInput:
    if not path.is_file():
        raise BriefRejectedError(f"image not found: {path}")
    mime_type = mimetypes.guess_type(path.name)[0] or ""
    if mime_type not in _IMAGE_TYPES:
        raise BriefRejectedError(f"{path.name}: use PNG, JPEG or WebP")
    return ImageInput(
        role=role,
        path=str(path.resolve()),
        mime_type=mime_type,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
