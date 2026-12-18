"""Generate one Nano Banana keyframe, the still a scene starts from, as a recorded attempt."""

import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Protocol
from uuid import UUID

from adrenaline.assets.store import MediaStore
from adrenaline.core.actor import Actor
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.errors import OutcomeUnknownError, ProviderError
from adrenaline.foundation.google.nano_banana import ImageRequest, ImageResult
from adrenaline.foundation.pricing import PricingCatalog, image_output_usage
from adrenaline.generation.nano_banana.compiler import KeyframeBrief, compile_keyframe
from adrenaline.media.probe import check_image, probe_image
from adrenaline.production.attempts import AttemptRecorder, AttemptView, Estimate, today
from adrenaline.production.models import AttemptStatus

NANO_BANANA_MODEL_ID = "google/gemini-nano-banana-2.1"
GENERATE_TIMEOUT_S = 180.0

type KeyframeEstimate = Estimate[ImageRequest]


class ImageJobs(Protocol):
    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult: ...


class KeyframeService:
    def __init__(
        self,
        sessions: SessionFactory,
        models: ModelCatalog,
        pricing: PricingCatalog,
        images: ImageJobs,
        media: MediaStore,
    ) -> None:
        self._models = models
        self._pricing = pricing
        self._images = images
        self._media = media
        self._attempts = AttemptRecorder(sessions, pricing)

    def estimate(self, brief: KeyframeBrief, *, on: date | None = None) -> KeyframeEstimate:
        model = self._models.get(NANO_BANANA_MODEL_ID)
        request = compile_keyframe(brief, model)
        usage = image_output_usage(model, request.image_size)
        cost = self._pricing.cost(model.id, usage, on or today())
        return Estimate(model=model, request=request, cost=cost)

    async def start(self, actor: Actor, estimate: KeyframeEstimate) -> UUID:
        return await self._attempts.start(actor, estimate, background=False)

    async def run(self, actor: Actor, attempt_id: UUID) -> AttemptView:
        attempt = await self._attempts.claim_for_submit(actor, attempt_id)
        request = ImageRequest.model_validate(attempt.request)
        try:
            result = await self._images.generate(request, timeout_s=GENERATE_TIMEOUT_S)
        except OutcomeUnknownError as error:
            return await self._attempts.finished(
                actor, attempt_id, AttemptStatus.OUTCOME_UNKNOWN, error=error
            )
        except ProviderError as error:
            return await self._attempts.finished(
                actor, attempt_id, AttemptStatus.FAILED, error=error
            )
        await self._attempts.accepted(actor, attempt_id, result.job_id)
        if result.image is None:
            return await self._attempts.finished(
                actor,
                attempt_id,
                AttemptStatus.FAILED,
                message=result.explanation,
                usage=result.usage,
            )
        extension = ".jpg" if result.mime_type == "image/jpeg" else ".png"
        key = f"{attempt.workspace_id}/attempts/{attempt.id}{extension}"
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / f"keyframe{extension}"
            local.write_bytes(result.image)
            facts = await probe_image(local)
            stored = await self._media.put_file(key, local)
        return await self._attempts.succeeded(
            actor,
            attempt_id,
            stored=stored,
            probe=asdict(facts),
            issues=check_image(facts, request.aspect_ratio),
            usage=result.usage,
        )
