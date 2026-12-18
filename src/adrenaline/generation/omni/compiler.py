"""Compile a clip brief into a Gemini Omni Flash request.

The compiler checks the brief against the model's catalogued limits, orders
the inputs the way Omni binds them (images in order, then the text), and adds
only documented role phrasing. The compiled request is plain data, stored
with every attempt, and fingerprinted so identical work can be recognised.
"""

import hashlib
import mimetypes
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from adrenaline.foundation.catalog import ModelSpec, VideoLimits
from adrenaline.foundation.google.omni import ImageInput, OmniRequest

COMPILER_VERSION = "omni-1"

Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ClipBrief(_Frozen):
    """What one clip should be. Written by a person (lab) or the planner (later)."""

    prompt: Prompt
    duration_s: int
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    first_frame: Path | None = None
    references: tuple[Path, ...] = ()


class BriefRejectedError(ValueError):
    """The brief asks for something the model cannot do."""


def compile_clip(brief: ClipBrief, model: ModelSpec) -> OmniRequest:
    limits = model.limits
    if not isinstance(limits, VideoLimits):
        raise BriefRejectedError(f"{model.id} does not generate video")
    _check(brief, limits)

    images: list[ImageInput] = []
    if brief.first_frame is not None:
        images.append(_image("first_frame", brief.first_frame))
    images += [_image("reference", path) for path in brief.references]

    return OmniRequest(
        compiler_version=COMPILER_VERSION,
        api_model=model.api_model,
        images=tuple(images),
        text=_text(brief),
        aspect_ratio=brief.aspect_ratio,
        duration_s=brief.duration_s,
        resolution=brief.resolution,
    )


def _check(brief: ClipBrief, limits: VideoLimits) -> None:
    problems: list[str] = []
    if not limits.duration_s.contains(brief.duration_s):
        problems.append(f"duration must be {limits.duration_s.min}-{limits.duration_s.max}s")
    if brief.aspect_ratio not in limits.aspect_ratios:
        problems.append(f"aspect ratio must be one of {', '.join(limits.aspect_ratios)}")
    if brief.resolution not in limits.resolutions:
        problems.append(f"resolution must be one of {', '.join(limits.resolutions)}")
    image_count = len(brief.references) + (brief.first_frame is not None)
    if image_count > limits.max_reference_images:
        problems.append(f"at most {limits.max_reference_images} images")
    if problems:
        raise BriefRejectedError("; ".join(problems))


def _image(role: Literal["first_frame", "reference"], path: Path) -> ImageInput:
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


def _text(brief: ClipBrief) -> str:
    # Omni binds images to roles through natural language, in input order.
    # The documented phrasing is added only when the prompt does not say it.
    text = brief.prompt
    lowered = text.lower()
    if brief.first_frame is not None and not (
        "starting frame" in lowered or "first frame" in lowered
    ):
        text += " Use the first image as the starting frame."
    if brief.references and "reference" not in lowered:
        text += " Use the other images as references for people and objects, not as frames."
    return text
