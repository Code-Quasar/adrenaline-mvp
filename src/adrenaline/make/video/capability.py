"""Make one Omni clip: upload its images, submit, follow the job, store the video.

This is only the work. The middleware around it records the attempt before
anything is sent, saves the job id the moment the work reports it, never
resends an ambiguous submit, prices the outcome and checks it. Following,
resuming and settling the job are the same for every long job (`JobStep`).
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from adrenaline.kernel.chain import Call
from adrenaline.kernel.factory import Kernel
from adrenaline.make.video.compiler import COMPILER_VERSION, compile_clip
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.platform.assets.capability import LocalMediaStore, MediaStore
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    ModelCatalog,
    ModelSpec,
    video_output_usage,
)
from adrenaline.platform.generation.capability import JobSnapshot, JobStep, MediaKind, StandIn
from adrenaline.platform.media.capability import Expectation, placeholder_clip
from adrenaline.platform.providers.errors import ProviderError
from adrenaline.platform.providers.google.omni import OmniAdapter, OmniRequest
from adrenaline.platform.providers.google.provider import GoogleProvider

OMNI_MODEL_ID = "google/gemini-omni-1.2-flash"
# On the Gemini platform the create call can stay open until the video is
# done, even in background mode, so a submit may take as long as generation.
# A shorter timeout turns an accepted, billed job into OUTCOME_UNKNOWN.
SUBMIT_TIMEOUT_S = 900.0


class OmniJobs(Protocol):
    """What the step needs from the Omni adapter (the port it consumes)."""

    async def upload_image(self, path: Path, *, sha256: str, mime_type: str) -> str: ...
    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        output_key: str,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot: ...
    async def poll(self, job_id: str) -> JobSnapshot: ...
    async def find_outputs(self, output_key: str) -> list[str]: ...
    async def download(self, video_uri: str) -> bytes: ...


class VideoStep(JobStep[ClipBrief, OmniRequest]):
    version = COMPILER_VERSION
    model_id = OMNI_MODEL_ID
    request_type = OmniRequest

    def __init__(
        self,
        models: ModelCatalog,
        omni: OmniJobs | None,
        media: MediaStore,
        *,
        poll_every_s: float = 5.0,
        wait_timeout_s: float = 1200.0,
    ) -> None:
        super().__init__(
            models,
            media,
            live=omni is not None,
            poll_every_s=poll_every_s,
            wait_timeout_s=wait_timeout_s,
        )
        self._omni_port = omni

    def compile(self, brief: ClipBrief, model: ModelSpec) -> OmniRequest:
        return compile_clip(brief, model)

    def units(self, model: ModelSpec, request: OmniRequest) -> Mapping[BillingUnit, int]:
        """The billable video output. Input is a few cents at most."""
        return video_output_usage(model, request.duration_s, request.resolution)

    async def stand_in(self, request: OmniRequest) -> StandIn:
        seconds = request.duration_s
        data, width, height = await placeholder_clip(request.aspect_ratio, seconds)
        return StandIn(data, ".simulated.mp4", width, height, MediaKind.VIDEO, seconds)

    def expectation(self, request: OmniRequest) -> Expectation:
        return Expectation(
            aspect_ratio=request.aspect_ratio, duration_s=request.duration_s, audio=True
        )

    async def submit(self, call: Call, request: OmniRequest) -> JobSnapshot:
        omni = self._omni()
        uris = {
            image.sha256: await omni.upload_image(
                Path(image.path), sha256=image.sha256, mime_type=image.mime_type
            )
            for image in request.images
        }
        return await omni.submit(
            request,
            uris,
            output_key=_output_folder(call),
            background=call.background,
            timeout_s=SUBMIT_TIMEOUT_S,
        )

    async def poll(self, job_id: str) -> JobSnapshot:
        return await self._omni().poll(job_id)

    async def find_outputs(self, call: Call) -> list[str]:
        if self._omni_port is None:
            return []
        return await self._omni_port.find_outputs(_output_folder(call))

    async def download(self, uri: str) -> bytes:
        return await self._omni().download(uri)

    def _omni(self) -> OmniJobs:
        if self._omni_port is None:
            raise ProviderError(
                "no video provider is configured; nothing was sent", provider="none"
            )
        return self._omni_port


def _output_folder(call: Call) -> str:
    """Where the provider writes this attempt's video, so a lost reply can be settled."""
    return f"{call.actor.workspace_id}/{call.attempt_id}"


def build(kernel: Kernel) -> VideoStep:
    """Without Google credentials the step is offline: it plans, it never sends."""
    google = kernel.optional("platform.providers.google", GoogleProvider)
    return VideoStep(
        kernel.get("platform.catalog", ModelCatalog),
        OmniAdapter(google) if google is not None else None,
        kernel.get("platform.assets", LocalMediaStore),
    )
