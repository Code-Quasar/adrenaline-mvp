"""Gemini Omni Flash adapter: submit, poll, download, cancel.

The adapter carries out a compiled `OmniRequest` and reports what happened.
It makes no creative or retry decisions. Paid submits go through the
provider's no-retry client; reads go through the ordinary one.
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from google.genai.interactions import Interaction
from pydantic import Field

from adrenaline.core import trace
from adrenaline.foundation.errors import TransientProviderError
from adrenaline.foundation.google.interactions import (
    FrozenRequest,
    ImageInput,
    JobUsage,
    errors_of,
    translate,
    usage_of,
)
from adrenaline.foundation.google.provider import GoogleProvider


class OmniRequest(FrozenRequest):
    """One Omni generation request, as data. Stored with every attempt."""

    compiler_version: str
    api_model: str
    images: tuple[ImageInput, ...]
    text: str
    aspect_ratio: str
    duration_s: int = Field(ge=1)
    resolution: str

    def response_format(self, output_uri: str) -> dict[str, str]:
        return {
            "type": "video",
            "delivery": "uri",
            "gcs_uri": output_uri,
            "aspect_ratio": self.aspect_ratio,
            "duration": f"{self.duration_s}s",
            "resolution": self.resolution,
        }


class JobState(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class JobSnapshot:
    job_id: str
    state: JobState
    provider_status: str
    video_uri: str | None
    usage: JobUsage | None
    errors: tuple[str, ...]


class OmniAdapter:
    def __init__(self, provider: GoogleProvider) -> None:
        self._provider = provider

    async def upload_image(self, path: Path, *, sha256: str, mime_type: str) -> str:
        """Put an input image in the exchange bucket; returns its gs:// URI."""
        return await self._provider.storage.put_input(path, sha256=sha256, mime_type=mime_type)

    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        output_key: str,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot:
        """Start paid generation. Raises `OutcomeUnknownError` when acceptance is in doubt.

        `image_uris` maps each input image's sha256 to its uploaded URI. The
        video is written under `outputs/<output_key>/` in the exchange bucket.
        `store=True` keeps the interaction retrievable, which reconciliation
        and later edits need; background mode requires it.
        """
        parts: list[dict[str, Any]] = [
            {"type": "image", "uri": image_uris[image.sha256], "mime_type": image.mime_type}
            for image in request.images
        ]
        parts.append({"type": "text", "text": request.text})
        response_format = request.response_format(
            self._provider.storage.uri(f"outputs/{output_key}/")
        )
        with trace.step(
            "google",
            "submit",
            model=request.api_model,
            input=parts,
            response_format=response_format,
            background=background,
            timeout_s=timeout_s,
        ) as out:
            try:
                interaction = await self._provider.billable_client.interactions.create(
                    model=request.api_model,
                    input=parts,
                    response_format=response_format,
                    background=background,
                    store=True,
                    timeout=timeout_s,
                )
            except Exception as error:
                raise translate(error, billable=True) from error
            if not isinstance(interaction, Interaction):
                raise TransientProviderError("unexpected stream from create", provider="google")
            snapshot = _snapshot(interaction)
            out.update(_facts(snapshot))
        return snapshot

    async def poll(self, job_id: str) -> JobSnapshot:
        with trace.step("google", "poll", job_id=job_id) as out:
            try:
                interaction = await self._provider.client.interactions.get(job_id)
            except Exception as error:
                raise translate(error, billable=False) from error
            snapshot = _snapshot(interaction)
            out.update(_facts(snapshot))
        return snapshot

    async def find_outputs(self, output_key: str) -> list[str]:
        """Videos already written for `output_key`: how an ambiguous submit is settled."""
        uris = await self._provider.storage.list(f"outputs/{output_key}/")
        return [uri for uri in uris if uri.endswith(".mp4")]

    async def download(self, video_uri: str) -> bytes:
        return await self._provider.storage.read(video_uri)

    async def cancel(self, job_id: str) -> None:
        with trace.step("google", "cancel", job_id=job_id):
            try:
                await self._provider.client.interactions.cancel(job_id)
            except Exception as error:
                raise translate(error, billable=False) from error


_STATES = {
    "completed": JobState.SUCCEEDED,
    "failed": JobState.FAILED,
    "incomplete": JobState.FAILED,
    "budget_exceeded": JobState.FAILED,
    "cancelled": JobState.CANCELLED,
}


def _facts(snapshot: JobSnapshot) -> dict[str, Any]:
    return {
        "job_id": snapshot.job_id,
        "provider_status": snapshot.provider_status,
        "state": snapshot.state,
        "video_uri": snapshot.video_uri,
        "usage": snapshot.usage,
        "errors": snapshot.errors,
    }


def _snapshot(interaction: Interaction) -> JobSnapshot:
    status = str(interaction.status)
    video = interaction.output_video
    return JobSnapshot(
        job_id=interaction.id or "",
        state=_STATES.get(status, JobState.RUNNING),
        provider_status=status,
        video_uri=video.uri if video is not None else None,
        usage=usage_of(interaction),
        errors=errors_of(interaction),
    )
