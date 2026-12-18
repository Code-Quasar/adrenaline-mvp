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
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol
from uuid import UUID

from adrenaline.assets.store import MediaStore
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog, ModelSpec
from adrenaline.foundation.errors import OutcomeUnknownError, ProviderError
from adrenaline.foundation.google.omni import JobSnapshot, JobState, JobUsage, OmniRequest
from adrenaline.foundation.pricing import BillingUnit, Cost, PricingCatalog, video_output_usage
from adrenaline.generation.omni.compiler import ClipBrief, compile_clip
from adrenaline.media.probe import ClipExpectation, check_clip, probe
from adrenaline.production.models import AttemptStatus, GenerationAttempt

OMNI_MODEL_ID = "google/gemini-omni-1.2-flash"
FOREGROUND_TIMEOUT_S = 900.0
BACKGROUND_SUBMIT_TIMEOUT_S = 60.0


class OmniJobs(Protocol):
    """What the service needs from the Omni adapter (the port it consumes)."""

    async def upload_image(self, path: Path, mime_type: str) -> str: ...
    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot: ...
    async def poll(self, job_id: str) -> JobSnapshot: ...
    async def download(self, video_uri: str) -> bytes: ...


@dataclass(frozen=True, slots=True)
class ClipEstimate:
    model: ModelSpec
    request: OmniRequest
    cost: Cost

    @property
    def usd(self) -> Decimal:
        return self.cost.usd


@dataclass(frozen=True, slots=True)
class AttemptView:
    id: UUID
    status: AttemptStatus
    provider_job_id: str | None
    estimated_usd: Decimal
    actual_usd: Decimal | None
    output_key: str | None
    validation_issues: list[str] | None
    error: str | None
    seconds_to_accept: float | None
    seconds_total: float | None


class ClipService:
    def __init__(
        self,
        sessions: SessionFactory,
        models: ModelCatalog,
        pricing: PricingCatalog,
        omni: OmniJobs,
        media: MediaStore,
    ) -> None:
        self._sessions = sessions
        self._models = models
        self._pricing = pricing
        self._omni = omni
        self._media = media

    def estimate(self, brief: ClipBrief, *, on: date | None = None) -> ClipEstimate:
        """Compile and price a clip. Output tokens only: input is a few cents at most."""
        model = self._models.get(OMNI_MODEL_ID)
        request = compile_clip(brief, model)
        usage = video_output_usage(model, request.duration_s, request.resolution)
        cost = self._pricing.cost(model.id, usage, on or _today())
        return ClipEstimate(model=model, request=request, cost=cost)

    async def start(self, actor: Actor, estimate: ClipEstimate, *, background: bool) -> UUID:
        """Record the attempt before anything is sent. The caller has authorized the spend."""
        async with self._sessions.begin() as session:
            attempt = GenerationAttempt(
                workspace_id=actor.workspace_id,
                model_id=estimate.model.id,
                compiler_version=estimate.request.compiler_version,
                fingerprint=estimate.request.fingerprint(),
                request=estimate.request.model_dump(mode="json"),
                background=background,
                status=AttemptStatus.SUBMITTING,
                estimated_usd=estimate.usd,
                estimate_price_versions=list(estimate.cost.price_versions),
                submitted_at=_now(),
            )
            session.add(attempt)
            await session.flush()
            return attempt.id

    async def submit(self, actor: Actor, attempt_id: UUID) -> JobSnapshot | None:
        attempt = await self._load(actor, attempt_id)
        if attempt.status is not AttemptStatus.SUBMITTING or attempt.provider_job_id:
            raise ConflictError(f"attempt is {attempt.status}; it will not be submitted again")
        request = OmniRequest.model_validate(attempt.request)
        try:
            uris = {
                image.sha256: await self._omni.upload_image(Path(image.path), image.mime_type)
                for image in request.images
            }
        except ProviderError as error:
            # Nothing billable was sent yet.
            await self._finish(actor, attempt_id, AttemptStatus.FAILED, error=error)
            return None
        try:
            snapshot = await self._omni.submit(
                request,
                uris,
                background=attempt.background,
                timeout_s=BACKGROUND_SUBMIT_TIMEOUT_S
                if attempt.background
                else FOREGROUND_TIMEOUT_S,
            )
        except OutcomeUnknownError as error:
            await self._finish(actor, attempt_id, AttemptStatus.OUTCOME_UNKNOWN, error=error)
            return None
        except ProviderError as error:
            await self._finish(actor, attempt_id, AttemptStatus.FAILED, error=error)
            return None
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.provider_job_id = snapshot.job_id
            row.status = AttemptStatus.RUNNING
            row.accepted_at = _now()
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
        attempt = await self._load(actor, attempt_id)
        if attempt.status is not AttemptStatus.RUNNING or attempt.provider_job_id is None:
            return _view(attempt)
        deadline = time.monotonic() + timeout_s
        while snapshot is None or snapshot.state is JobState.RUNNING:
            if snapshot is not None:
                if time.monotonic() > deadline:
                    return _view(attempt)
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
        await self._finish(actor, attempt_id, status, message=message, usage=snapshot.usage)
        return _view(await self._load(actor, attempt_id))

    async def collect(self, actor: Actor, attempt_id: UUID, snapshot: JobSnapshot) -> AttemptView:
        """Download, store, probe and price a finished job."""
        attempt = await self._load(actor, attempt_id)
        if snapshot.video_uri is None:
            await self._finish(
                actor,
                attempt_id,
                AttemptStatus.FAILED,
                message="completed without a video",
                usage=snapshot.usage,
            )
            return _view(await self._load(actor, attempt_id))
        request = OmniRequest.model_validate(attempt.request)
        data = await self._omni.download(snapshot.video_uri)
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
        actual = self._actual_cost(attempt.model_id, snapshot.usage)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = AttemptStatus.SUCCEEDED
            row.output_key = stored.key
            row.output_sha256 = stored.sha256
            row.output_bytes = stored.size
            row.probe = asdict(facts)
            row.validation_issues = issues
            row.usage = asdict(snapshot.usage) if snapshot.usage else None
            row.actual_usd = actual.usd if actual else None
            row.actual_price_versions = list(actual.price_versions) if actual else None
            row.finished_at = _now()
        return _view(await self._load(actor, attempt_id))

    async def get(self, actor: Actor, attempt_id: UUID) -> AttemptView:
        return _view(await self._load(actor, attempt_id))

    def _actual_cost(self, model_id: str, usage: JobUsage | None) -> Cost | None:
        if usage is None:
            return None
        units: dict[BillingUnit, int] = {BillingUnit.INPUT_TOKENS: usage.input_tokens}
        text = usage.output_tokens_by_modality.get("text", 0)
        units[BillingUnit.OUTPUT_TOKENS] = text
        # Everything that is not text is billed at the video rate; the raw
        # breakdown is stored with the attempt for later reconciliation.
        units[BillingUnit.OUTPUT_VIDEO_TOKENS] = usage.total_output_tokens - text
        return self._pricing.cost(model_id, units, _today())

    async def _load(self, actor: Actor, attempt_id: UUID) -> GenerationAttempt:
        async with self._sessions() as session:
            attempt = await session.get(GenerationAttempt, attempt_id)
        if attempt is None or attempt.workspace_id != actor.workspace_id:
            raise NotFoundError("attempt not found")
        return attempt

    async def _finish(
        self,
        actor: Actor,
        attempt_id: UUID,
        status: AttemptStatus,
        *,
        error: ProviderError | None = None,
        message: str | None = None,
        usage: JobUsage | None = None,
    ) -> None:
        await self._load(actor, attempt_id)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = status
            row.error_kind = type(error).__name__ if error else None
            row.error_message = str(error) if error else message
            if usage is not None:
                row.usage = asdict(usage)
                actual = self._actual_cost(row.model_id, usage)
                row.actual_usd = actual.usd if actual else None
                row.actual_price_versions = list(actual.price_versions) if actual else None
            row.finished_at = _now()


def _view(attempt: GenerationAttempt) -> AttemptView:
    def seconds(end: datetime | None) -> float | None:
        if end is None or attempt.submitted_at is None:
            return None
        return (end - attempt.submitted_at).total_seconds()

    return AttemptView(
        id=attempt.id,
        status=attempt.status,
        provider_job_id=attempt.provider_job_id,
        estimated_usd=attempt.estimated_usd,
        actual_usd=attempt.actual_usd,
        output_key=attempt.output_key,
        validation_issues=attempt.validation_issues,
        error=attempt.error_message,
        seconds_to_accept=seconds(attempt.accepted_at),
        seconds_total=seconds(attempt.finished_at),
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()
