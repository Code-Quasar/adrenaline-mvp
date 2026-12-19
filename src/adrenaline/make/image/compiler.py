"""Compile a keyframe brief into a Nano Banana request.

A keyframe is a still that a video scene starts from, most often the
presenter: generating it once and passing it to every scene as the first
frame or a reference is what keeps a presenter consistent across scenes.
"""

from adrenaline.core import trace
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.inputs import BriefRejectedError, image_input
from adrenaline.platform.catalog.capability import ImageLimits, ModelSpec
from adrenaline.platform.providers.google.nano_banana import ImageRequest

__all__ = ["COMPILER_VERSION", "BriefRejectedError", "KeyframeBrief", "compile_keyframe"]

COMPILER_VERSION = "nano-banana-1"


def _compile_keyframe(brief: KeyframeBrief, model: ModelSpec) -> ImageRequest:
    limits = model.limits
    if not isinstance(limits, ImageLimits):
        raise BriefRejectedError(f"{model.id} does not generate images")
    problems: list[str] = []
    if brief.aspect_ratio not in limits.aspect_ratios:
        problems.append(f"aspect ratio must be one of {', '.join(limits.aspect_ratios)}")
    if brief.image_size not in limits.image_sizes:
        problems.append(f"size must be one of {', '.join(limits.image_sizes)}")
    if len(brief.references) > limits.max_reference_images:
        problems.append(f"at most {limits.max_reference_images} reference images")
    if problems:
        raise BriefRejectedError("; ".join(problems))

    text = brief.prompt
    if brief.references and "reference" not in text.lower():
        text += " Use the provided images as references for the people and products shown."
    return ImageRequest(
        compiler_version=COMPILER_VERSION,
        api_model=model.api_model,
        images=tuple(image_input("reference", path) for path in brief.references),
        text=text,
        aspect_ratio=brief.aspect_ratio,
        image_size=brief.image_size,
    )


def compile_keyframe(brief: KeyframeBrief, model: ModelSpec) -> ImageRequest:
    with trace.step(
        "compiler", "compile keyframe", version=COMPILER_VERSION, model=model.id, brief=brief
    ) as out:
        request = _compile_keyframe(brief, model)
        out.update(request=request.model_dump(mode="json"), fingerprint=request.fingerprint())
    return request
