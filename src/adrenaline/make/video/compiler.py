"""Compile a clip brief into a Gemini Omni Flash request.

The compiler checks the brief against the model's catalogued limits, orders
the inputs the way Omni binds them (images in order, then the text), and adds
only documented role phrasing. The compiled request is plain data, stored
with every attempt, and fingerprinted so identical work can be recognised.
"""

from adrenaline.core import trace
from adrenaline.make.inputs import BriefRejectedError, image_input
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.platform.catalog.capability import ModelSpec, VideoLimits
from adrenaline.platform.providers.google.interactions import ImageInput
from adrenaline.platform.providers.google.omni import OmniRequest

COMPILER_VERSION = "omni-1"

__all__ = ["COMPILER_VERSION", "BriefRejectedError", "ClipBrief", "compile_clip"]


def _compile_clip(brief: ClipBrief, model: ModelSpec) -> OmniRequest:
    limits = model.limits
    if not isinstance(limits, VideoLimits):
        raise BriefRejectedError(f"{model.id} does not generate video")
    _check(brief, limits)

    images: list[ImageInput] = []
    if brief.first_frame is not None:
        images.append(image_input("first_frame", brief.first_frame))
    images += [image_input("reference", path) for path in brief.references]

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


def compile_clip(brief: ClipBrief, model: ModelSpec) -> OmniRequest:
    with trace.step(
        "compiler", "compile clip", version=COMPILER_VERSION, model=model.id, brief=brief
    ) as out:
        request = _compile_clip(brief, model)
        out.update(request=request.model_dump(mode="json"), fingerprint=request.fingerprint())
    return request
