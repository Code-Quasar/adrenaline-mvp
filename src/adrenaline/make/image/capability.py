"""Make one Nano Banana keyframe: the still a scene starts from.

This is only the work: compile the brief, send it, store and probe what came
back. Pricing, approval, the attempt ledger, the run mode and quality checks
are middleware the kernel runs around it.
"""

from collections.abc import Mapping
from typing import Protocol

from adrenaline.kernel.chain import Call, Outcome, OutcomeStatus
from adrenaline.kernel.factory import Kernel
from adrenaline.make.image.compiler import COMPILER_VERSION, compile_keyframe
from adrenaline.make.image.placeholder import placeholder_png
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.platform.assets.capability import LocalMediaStore, MediaStore
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    ModelCatalog,
    ModelSpec,
    image_output_usage,
)
from adrenaline.platform.generation.capability import MediaKind, MediaStep, StandIn
from adrenaline.platform.media.capability import Expectation
from adrenaline.platform.providers.errors import ProviderError
from adrenaline.platform.providers.google.nano_banana import (
    ImageRequest,
    ImageResult,
    NanoBananaAdapter,
)
from adrenaline.platform.providers.google.provider import GoogleProvider

NANO_BANANA_MODEL_ID = "google/gemini-nano-banana-2.1"
GENERATE_TIMEOUT_S = 180.0


class ImageJobs(Protocol):
    """What the step needs from an image model (the port it consumes)."""

    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult: ...


class ImageStep(MediaStep[KeyframeBrief, ImageRequest]):
    version = COMPILER_VERSION
    model_id = NANO_BANANA_MODEL_ID
    request_type = ImageRequest

    def __init__(self, models: ModelCatalog, images: ImageJobs | None, media: MediaStore) -> None:
        super().__init__(models, media, live=images is not None)
        self._images = images

    def compile(self, brief: KeyframeBrief, model: ModelSpec) -> ImageRequest:
        return compile_keyframe(brief, model)

    def units(self, model: ModelSpec, request: ImageRequest) -> Mapping[BillingUnit, int]:
        """The billable image output. Input and thinking tokens are extra."""
        return image_output_usage(model, request.image_size)

    def expectation(self, request: ImageRequest) -> Expectation:
        return Expectation(aspect_ratio=request.aspect_ratio)

    async def stand_in(self, request: ImageRequest) -> StandIn:
        data, width, height = placeholder_png(request.aspect_ratio)
        return StandIn(data, ".simulated.png", width, height)

    async def perform(self, call: Call) -> Outcome:
        if self._images is None:
            raise ProviderError(
                "no image provider is configured; nothing was sent", provider="none"
            )
        result = await self._images.generate(self.request(call), timeout_s=GENERATE_TIMEOUT_S)
        await call.accept(result.job_id)
        if result.image is None:
            return Outcome(OutcomeStatus.FAILED, message=result.explanation, usage=result.usage)
        extension = ".jpg" if result.mime_type == "image/jpeg" else ".png"
        return await self.store(call, result.image, extension, MediaKind.IMAGE, result.usage)


def build(kernel: Kernel) -> ImageStep:
    """Without Google credentials the step is offline: it plans, it never sends."""
    google = kernel.optional("platform.providers.google", GoogleProvider)
    return ImageStep(
        kernel.get("platform.catalog", ModelCatalog),
        NanoBananaAdapter(google) if google is not None else None,
        kernel.get("platform.assets", LocalMediaStore),
    )
