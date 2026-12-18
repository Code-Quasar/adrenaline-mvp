"""Generate one Omni clip, with the attempt recorded at every step.

The steps are separate methods (start, submit, wait, collect) so they can
later become Temporal activities unchanged. The order is what makes paid work
safe:

1. The attempt row is committed before the request is sent.
2. The provider's job id is saved as soon as it is known.
3. An ambiguous submit becomes OUTCOME_UNKNOWN and is never resent here.
"""

import asyncio
import tempfile
import time
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Protocol
from uuid import UUID

from adrenaline.assets.store import MediaStore
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.errors import OutcomeUnknownError, ProviderError
from adrenaline.foundation.google.interactions import JobUsage
from adrenaline.foundation.google.omni import JobSnapshot, JobState, OmniRequest
from adrenaline.foundation.pricing import PricingCatalog, video_output_usage
from adrenaline.generation.omni.compiler import ClipBrief, compile_clip
from adrenaline.media.probe import ClipExpectation, check_clip, probe
from adrenaline.production.attempts import AttemptRecorder, AttemptView, Estimate, today
from adrenaline.production.models import AttemptStatus

OMNI_MODEL_ID = "google/gemini-omni-1.2-flash"
# On the Gemini platform the create call can stay open until the video is
# done, even in background mode, so a submit may take as long as generation.
# A shorter timeout turns an accepted, billed job into OUTCOME_UNKNOWN.
SUBMIT_TIMEOUT_S = 900.0

type ClipEstimate = Estimate[OmniRequest]


class OmniJobs(Protocol):
    """What the service needs from the Omni adapter (the port it consumes)."""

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


class ClipService:
    def __init__(
        self,
        sessions: SessionFactory,
        models: ModelCatalog,
        pricing: PricingCatalog,
        omni: OmniJobs,
        media: MediaStore,
    ) -> None:
        self._models = models
        self._pricing = pricing
        self._omni = omni
        self._media = media
        self._attempts = AttemptRecorder(sessions, pricing)

    def estimate(self, brief: ClipBrief, *, on: date | None = None) -> ClipEstimate:
        """Compile and price a clip. Output tokens only: input is a few cents at most."""
        model = self._models.get(OMNI_MODEL_ID)
        request = compile_clip(brief, model)
        usage = video_output_usage(model, request.duration_s, request.resolution)
        cost = self._pricing.cost(model.id, usage, on or today())
        return Estimate(model=model, request=request, cost=cost)

    async def start(self, actor: Actor, estimate: ClipEstimate, *, background: bool) -> UUID:
        return await self._attempts.start(actor, estimate, background=background)

    async def submit(self, actor: Actor, attempt_id: UUID) -> JobSnapshot | None:
        attempt = await self._attempts.claim_for_submit(actor, attempt_id)
        request = OmniRequest.model_validate(attempt.request)
        try:
            uris = {
                image.sha256: await self._omni.upload_image(
                    Path(image.path), sha256=image.sha256, mime_type=image.mime_type
                )
                for image in request.images
            }
        except ProviderError as error:
            # Nothing billable was sent yet.
            await self._attempts.finished(actor, attempt_id, AttemptStatus.FAILED, error=error)
            return None
        try:
            snapshot = await self._omni.submit(
                request,
                uris,
                output_key=_output_key(attempt.workspace_id, attempt.id),
                background=attempt.background,
                timeout_s=SUBMIT_TIMEOUT_S,
            )
        except OutcomeUnknownError as error:
            await self._attempts.finished(
                actor, attempt_id, AttemptStatus.OUTCOME_UNKNOWN, error=error
            )
            return None
        except ProviderError as error:
            await self._attempts.finished(actor, attempt_id, AttemptStatus.FAILED, error=error)
            return None
        await self._attempts.accepted(actor, attempt_id, snapshot.job_id)
        return snapshot

    async def wait(
        self,
        actor: Actor,
        attempt_id: UUID,
        snapshot: JobSnapshot | None = None,
        *,
        poll_every_s: float = 5.0,
        timeout_s: float = 1200.0,
    ) -> AttemptView:
        """Poll until the job ends, then collect. Leaves RUNNING attempts resumable."""
        attempt = await self._attempts.load(actor, attempt_id)
        if attempt.status is not AttemptStatus.RUNNING or attempt.provider_job_id is None:
            return await self._attempts.view(actor, attempt_id)
        deadline = time.monotonic() + timeout_s
        while snapshot is None or snapshot.state is JobState.RUNNING:
            if snapshot is not None:
                if time.monotonic() > deadline:
                    trace.event("engine", "still running", final=True, waited_s=timeout_s)
                    return await self._attempts.view(actor, attempt_id)
                trace.event("engine", "waiting", seconds=poll_every_s)
                await asyncio.sleep(poll_every_s)
            try:
                snapshot = await self._omni.poll(attempt.provider_job_id)
            except ProviderError:
                if time.monotonic() > deadline:
                    raise
                snapshot = None  # transient read failure; the job is unaffected
                await asyncio.sleep(poll_every_s)
        if snapshot.state is JobState.SUCCEEDED:
            return await self.collect(actor, attempt_id, snapshot)
        status = (
            AttemptStatus.CANCELLED
            if snapshot.state is JobState.CANCELLED
            else AttemptStatus.FAILED
        )
        message = "; ".join(snapshot.errors) or f"provider status {snapshot.provider_status}"
        return await self._attempts.finished(
            actor, attempt_id, status, message=message, usage=snapshot.usage
        )

    async def collect(self, actor: Actor, attempt_id: UUID, snapshot: JobSnapshot) -> AttemptView:
        """Download, store, probe and price a finished job."""
        if snapshot.video_uri is None:
            message = "; ".join(snapshot.errors) or "completed without a video"
            return await self._attempts.finished(
                actor, attempt_id, AttemptStatus.FAILED, message=message, usage=snapshot.usage
            )
        return await self._store(actor, attempt_id, snapshot.video_uri, snapshot.usage)

    async def reconcile(self, actor: Actor, attempt_id: UUID) -> AttemptView:
        """Settle an OUTCOME_UNKNOWN attempt from what the provider actually wrote.

        Nothing is resent. If the video exists in the attempt's output folder,
        the job ran: store it and mark the attempt succeeded. Its billed usage
        is unknown here (the provider's reply was lost), so no actual cost is
        recorded. If nothing is there yet, the attempt stays unknown.
        """
        attempt = await self._attempts.load(actor, attempt_id)
        if attempt.status is not AttemptStatus.OUTCOME_UNKNOWN:
            return await self._attempts.view(actor, attempt_id)
        outputs = await self._omni.find_outputs(_output_key(attempt.workspace_id, attempt.id))
        if not outputs:
            trace.event("engine", "no video yet", final=True, attempt_status=attempt.status)
            return await self._attempts.view(actor, attempt_id)
        return await self._store(actor, attempt_id, sorted(outputs)[0], None)

    async def _store(
        self, actor: Actor, attempt_id: UUID, video_uri: str, usage: JobUsage | None
    ) -> AttemptView:
        attempt = await self._attempts.load(actor, attempt_id)
        request = OmniRequest.model_validate(attempt.request)
        data = await self._omni.download(video_uri)
        key = f"{attempt.workspace_id}/attempts/{attempt.id}.mp4"
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "clip.mp4"
            local.write_bytes(data)
            facts = await probe(local)
            stored = await self._media.put_file(key, local)
        issues = check_clip(
            facts,
            ClipExpectation(
                duration_s=request.duration_s, aspect_ratio=request.aspect_ratio, audio=True
            ),
        )
        return await self._attempts.succeeded(
            actor,
            attempt_id,
            stored=stored,
            probe=asdict(facts),
            issues=issues,
            usage=usage,
        )

    async def get(self, actor: Actor, attempt_id: UUID) -> AttemptView:
        return await self._attempts.view(actor, attempt_id)


def _output_key(workspace_id: UUID, attempt_id: UUID) -> str:
    return f"{workspace_id}/{attempt_id}"
