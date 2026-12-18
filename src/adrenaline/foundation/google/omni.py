"""Gemini Omni Flash adapter: submit, poll, download, cancel.

The adapter carries out a compiled `OmniRequest` and reports what happened.
It makes no creative or retry decisions. Paid submits go through the
provider's no-retry client; reads go through the ordinary one.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from google.genai import types
from google.genai.interactions import Interaction
from pydantic import BaseModel, ConfigDict, Field

from adrenaline.foundation.errors import ProviderError, TransientProviderError
from adrenaline.foundation.google.errors import translate_google_error
from adrenaline.foundation.google.provider import GoogleProvider

_FILE_POLL_S = 2.0
_FILE_WAIT_S = 120.0


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ImageInput(_Frozen):
    """An input image, identified by content; uploaded to the Files API at submit."""

    role: Literal["first_frame", "reference"]
    path: str
    mime_type: str
    sha256: str


class OmniRequest(_Frozen):
    """One Omni generation request, as data. Stored with every attempt."""

    compiler_version: str
    api_model: str
    images: tuple[ImageInput, ...]
    text: str
    aspect_ratio: str
    duration_s: int = Field(ge=1)
    resolution: str

    def fingerprint(self) -> str:
        """Identity of the work: same fingerprint, same request, same model."""
        identity = self.model_dump(mode="json")
        for image in identity["images"]:
            del image["path"]  # where a file sits does not change the work
        canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def response_format(self) -> dict[str, str]:
        return {
            "type": "video",
            "delivery": "uri",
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
class JobUsage:
    input_tokens: int
    output_tokens_by_modality: dict[str, int]
    total_output_tokens: int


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

    async def upload_image(self, path: Path, mime_type: str) -> str:
        """Upload a reference image to the Files API; returns its URI once ACTIVE."""
        client = self._provider.client
        try:
            uploaded = await client.files.upload(
                file=path, config=types.UploadFileConfig(mime_type=mime_type)
            )
            return await self._wait_active(uploaded)
        except Exception as error:
            raise _translate(error, billable=False) from error

    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot:
        """Start paid generation. Raises `OutcomeUnknownError` when acceptance is in doubt.

        `image_uris` maps each input image's sha256 to its uploaded URI.
        `store=True` keeps the interaction retrievable, which reconciliation
        and later edits need; background mode requires it.
        """
        parts: list[dict[str, Any]] = [
            {"type": "image", "uri": image_uris[image.sha256], "mime_type": image.mime_type}
            for image in request.images
        ]
        parts.append({"type": "text", "text": request.text})
        try:
            interaction = await self._provider.billable_client.interactions.create(
                model=request.api_model,
                input=parts,
                response_format=request.response_format(),
                background=background,
                store=True,
                timeout=timeout_s,
            )
        except Exception as error:
            raise _translate(error, billable=True) from error
        if not isinstance(interaction, Interaction):
            raise TransientProviderError("unexpected stream from create", provider="google")
        return _snapshot(interaction)

    async def poll(self, job_id: str) -> JobSnapshot:
        try:
            interaction = await self._provider.client.interactions.get(job_id)
        except Exception as error:
            raise _translate(error, billable=False) from error
        return _snapshot(interaction)

    async def download(self, video_uri: str) -> bytes:
        client = self._provider.client
        try:
            name = file_name(video_uri)
            await self._wait_active(await client.files.get(name=name))
            # Pass the bare file name: the SDK only parses https:// URIs itself.
            data = await client.files.download(file=name)
        except Exception as error:
            raise _translate(error, billable=False) from error
        if not data:
            raise TransientProviderError("empty download", provider="google")
        return data

    async def cancel(self, job_id: str) -> None:
        try:
            await self._provider.client.interactions.cancel(job_id)
        except Exception as error:
            raise _translate(error, billable=False) from error

    async def _wait_active(self, file: types.File) -> str:
        waited = 0.0
        while True:
            state = file.state.name if file.state is not None else "STATE_UNSPECIFIED"
            if state == "ACTIVE" and file.uri:
                return file.uri
            if state == "FAILED":
                raise TransientProviderError("file processing failed", provider="google")
            if waited >= _FILE_WAIT_S:
                raise TransientProviderError("file never became active", provider="google")
            await asyncio.sleep(_FILE_POLL_S)
            waited += _FILE_POLL_S
            file = await self._provider.client.files.get(name=file.name or "")


def file_name(uri: str) -> str:
    """`files/<id>` from any form of a Files API URI."""
    marker = "files/"
    if marker not in uri:
        raise TransientProviderError(f"unexpected video URI shape: {uri}", provider="google")
    return marker + uri.split(marker, 1)[1].split("?", 1)[0].split(":", 1)[0]


def _translate(error: Exception, *, billable: bool) -> ProviderError | Exception:
    return translate_google_error(error, billable=billable) or error


_STATES = {
    "completed": JobState.SUCCEEDED,
    "failed": JobState.FAILED,
    "incomplete": JobState.FAILED,
    "budget_exceeded": JobState.FAILED,
    "cancelled": JobState.CANCELLED,
}


def _snapshot(interaction: Interaction) -> JobSnapshot:
    status = str(interaction.status)
    video = interaction.output_video
    usage = interaction.usage
    return JobSnapshot(
        job_id=interaction.id or "",
        state=_STATES.get(status, JobState.RUNNING),
        provider_status=status,
        video_uri=video.uri if video is not None else None,
        usage=(
            JobUsage(
                input_tokens=usage.total_input_tokens or 0,
                output_tokens_by_modality={
                    str(m.modality).lower(): m.tokens or 0
                    for m in usage.output_tokens_by_modality or []
                },
                total_output_tokens=usage.total_output_tokens or 0,
            )
            if usage is not None
            else None
        ),
        errors=tuple(f"{e.code}: {e.message}" for e in interaction.errors or []),
    )
