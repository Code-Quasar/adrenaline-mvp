"""Nano Banana image adapter: one synchronous, paid generation.

Images are small and fast, so the request runs in the foreground and the
image comes back inline. Input images go through the exchange bucket, as for
Omni. Like Omni, the paid call goes through the no-retry client.
"""

import base64
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.genai.interactions import Interaction

from adrenaline.core import trace
from adrenaline.kernel.contract import FrozenRequest
from adrenaline.platform.providers.errors import TransientProviderError
from adrenaline.platform.providers.google.interactions import (
    ImageInput,
    JobUsage,
    errors_of,
    translate,
    usage_of,
)
from adrenaline.platform.providers.google.provider import GoogleProvider


class ImageRequest(FrozenRequest):
    """One Nano Banana generation request, as data. Stored with every attempt."""

    compiler_version: str
    api_model: str
    images: tuple[ImageInput, ...]
    text: str
    aspect_ratio: str
    image_size: str

    def response_format(self) -> dict[str, str]:
        return {
            "type": "image",
            "delivery": "inline",
            "aspect_ratio": self.aspect_ratio,
            "image_size": self.image_size,
        }


@dataclass(frozen=True, slots=True)
class ImageResult:
    job_id: str
    provider_status: str
    image: bytes | None
    mime_type: str | None
    usage: JobUsage | None
    # Why there is no image, when there is none: errors or the model's text.
    explanation: str | None


class NanoBananaAdapter:
    def __init__(self, provider: GoogleProvider) -> None:
        self._provider = provider

    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult:
        """Paid generation. Raises `OutcomeUnknownError` when acceptance is in doubt."""
        storage = self._provider.storage
        parts: list[dict[str, Any]] = [
            {
                "type": "image",
                "uri": await storage.put_input(
                    Path(image.path), sha256=image.sha256, mime_type=image.mime_type
                ),
                "mime_type": image.mime_type,
            }
            for image in request.images
        ]
        parts.append({"type": "text", "text": request.text})
        with trace.step(
            "google",
            "generate image",
            model=request.api_model,
            input=parts,
            response_format=request.response_format(),
            timeout_s=timeout_s,
        ) as out:
            try:
                interaction = await self._provider.billable_client.interactions.create(
                    model=request.api_model,
                    input=parts,
                    response_format=request.response_format(),
                    store=True,
                    timeout=timeout_s,
                )
            except Exception as error:
                raise translate(error, billable=True) from error
            if not isinstance(interaction, Interaction):
                raise TransientProviderError("unexpected stream from create", provider="google")
            result = await self._result(interaction)
            out.update(
                job_id=result.job_id,
                provider_status=result.provider_status,
                image=result.image,
                mime_type=result.mime_type,
                usage=result.usage,
                explanation=result.explanation,
            )
        return result

    async def _result(self, interaction: Interaction) -> ImageResult:
        output = interaction.output_image
        image: bytes | None = None
        if output is not None and output.data:
            image = base64.b64decode(output.data)
        elif output is not None and output.uri:
            image = await self._provider.storage.read(output.uri)
        errors = errors_of(interaction)
        explanation = None
        if image is None:
            explanation = "; ".join(errors) or interaction.output_text or "no image returned"
        return ImageResult(
            job_id=interaction.id or "",
            provider_status=str(interaction.status),
            image=image,
            mime_type=output.mime_type if output is not None else None,
            usage=usage_of(interaction),
            explanation=explanation,
        )
