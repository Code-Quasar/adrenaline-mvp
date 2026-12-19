"""Application service behind the local Engine Console HTTP API."""

import asyncio
import mimetypes
from collections.abc import AsyncIterator, Coroutine
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi.sse import ServerSentEvent

from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.errors import NotFoundError
from adrenaline.core.ids import new_id
from adrenaline.core.settings import Settings
from adrenaline.kernel import modes
from adrenaline.kernel.chain import Call, Work
from adrenaline.kernel.graph import GraphBuilder
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.registry import Registry
from adrenaline.kernel.runner import Runner
from adrenaline.make.image.capability import NANO_BANANA_MODEL_ID, ImageStep
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.video.capability import OMNI_MODEL_ID, VideoStep
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.middleware.cost.capability import CostMiddleware, Estimate
from adrenaline.middleware.ledger.capability import AttemptRecorder, AttemptView
from adrenaline.middleware.ledger.models import AttemptStatus
from adrenaline.middleware.ledger.trace_store import EventWriter, TraceHub, load_events
from adrenaline.platform.assets.capability import MediaStore, StoredObject, validate_key
from adrenaline.platform.catalog.capability import ImageLimits, ModelCatalog, VideoLimits
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.tenancy.lab import lab_actor
from adrenaline.platform.tenancy.service import TenancyService

from .schemas import (
    AttemptResponse,
    ClipBriefInput,
    EstimateResponse,
    KeyframeBriefInput,
)

_TERMINAL = {
    AttemptStatus.SUCCEEDED,
    AttemptStatus.FAILED,
    AttemptStatus.OUTCOME_UNKNOWN,
    AttemptStatus.CANCELLED,
}


@dataclass(frozen=True, slots=True)
class UploadedMedia:
    stored: StoredObject
    name: str
    mime_type: str


class Console:
    """Coordinates console runs without exposing provider clients to HTTP handlers."""

    def __init__(
        self,
        *,
        settings: Settings,
        sessions: SessionFactory,
        models: ModelCatalog,
        cost: CostMiddleware,
        attempts: AttemptRecorder,
        runner: Runner,
        media: MediaStore,
        tenancy: TenancyService,
        keyframes: ImageStep,
        clips: VideoStep,
    ) -> None:
        self.settings = settings
        self.sessions = sessions
        self.models = models
        self.cost = cost
        self.attempts = attempts
        self.runner = runner
        self.media = media
        self.tenancy = tenancy
        self.keyframes = keyframes
        self.clips = clips
        self.hub = TraceHub()
        self.writer = EventWriter(sessions)
        self._actor: Actor | None = None
        self._actor_lock = asyncio.Lock()
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        trace.add_sink(self.writer)
        trace.add_sink(self.hub)
        self._started = True
        await self.actor()

    async def aclose(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.writer.drain()
        if self._started:
            trace.remove_sink(self.writer)
            trace.remove_sink(self.hub)
            self._started = False

    async def actor(self) -> Actor:
        if self._actor is not None:
            return self._actor
        async with self._actor_lock:
            if self._actor is None:
                self._actor = await lab_actor(self.tenancy)
        return self._actor

    def options(self) -> dict[str, Any]:
        image = self.models.get(NANO_BANANA_MODEL_ID)
        video = self.models.get(OMNI_MODEL_ID)
        if not isinstance(image.limits, ImageLimits) or not isinstance(video.limits, VideoLimits):
            raise RuntimeError("console generation model catalog is inconsistent")
        return {
            "max_usd": self.settings.console_max_usd,
            "uploads": {"mime_types": ["image/png", "image/jpeg", "image/webp"]},
            "keyframe": {
                "model_id": image.id,
                "model_name": image.display_name,
                "aspect_ratios": image.limits.aspect_ratios,
                "image_sizes": image.limits.image_sizes,
                "max_references": image.limits.max_reference_images,
                "defaults": {"aspect_ratio": "9:16", "image_size": "2K"},
            },
            "clip": {
                "model_id": video.id,
                "model_name": video.display_name,
                "duration": video.limits.duration_s.model_dump(),
                "aspect_ratios": video.limits.aspect_ratios,
                "resolutions": video.limits.resolutions,
                "max_images": video.limits.max_reference_images,
                "defaults": {
                    "duration_s": 6,
                    "aspect_ratio": "9:16",
                    "resolution": "720p",
                    "background": True,
                },
            },
        }

    def engine(self) -> dict[str, Any]:
        return {
            "models": [model.model_dump(mode="json") for model in self.models],
            "prices": [
                entry.model_dump(mode="json", by_alias=True) for entry in self.cost.pricing.entries
            ],
        }

    def graph(self) -> dict[str, Any]:
        """The engine graph, read from the manifests on disk at each call."""
        return GraphBuilder(Registry.discover()).build()

    async def upload(self, *, name: str, mime_type: str, data: bytes) -> UploadedMedia:
        allowed = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
        if mime_type not in allowed:
            raise ValueError("use a PNG, JPEG or WebP image")
        if not data:
            raise ValueError("the uploaded image is empty")
        key = f"uploads/{new_id().hex}{allowed[mime_type]}"
        stored = await self.media.put_bytes(key, data)
        return UploadedMedia(stored=stored, name=name, mime_type=mime_type)

    async def estimate_keyframe(self, brief: KeyframeBriefInput) -> EstimateResponse:
        call = await self._quote(self.keyframes, await self._keyframe_brief(brief))
        return _estimate_response(call.estimate)

    async def estimate_clip(self, brief: ClipBriefInput) -> EstimateResponse:
        call = await self._quote(self.clips, await self._clip_brief(brief))
        return _estimate_response(call.estimate)

    async def start_keyframe(
        self, brief: KeyframeBriefInput, confirmed: Decimal, mode: Mode = Mode.PRODUCE
    ) -> UUID:
        return await self._start(self.keyframes, await self._keyframe_brief(brief), confirmed, mode)

    async def start_clip(
        self, brief: ClipBriefInput, confirmed: Decimal, mode: Mode = Mode.PRODUCE
    ) -> UUID:
        return await self._start(
            self.clips,
            await self._clip_brief(brief),
            confirmed,
            mode,
            background=brief.background,
        )

    async def recent(self, *, limit: int = 50) -> list[AttemptResponse]:
        actor = await self.actor()
        return [_attempt_response(view) for view in await self.attempts.recent(actor, limit=limit)]

    async def attempt(self, attempt_id: UUID) -> AttemptResponse:
        return _attempt_response(await self.attempts.view(await self.actor(), attempt_id))

    async def events(self, attempt_id: UUID) -> AsyncIterator[ServerSentEvent]:
        actor = await self.actor()
        await self.attempts.load(actor, attempt_id)
        queue = self.hub.subscribe(attempt_id)
        seen: set[UUID] = set()
        try:
            await self.writer.drain()
            saved = await load_events(self.sessions, self.attempts, actor, attempt_id)
            for event in saved:
                seen.add(event.id)
                yield ServerSentEvent(data=event.to_json(), id=str(event.id), event="trace")
            view = await self.attempts.view(actor, attempt_id)
            if view.status in _TERMINAL:
                yield _complete_event(view)
                return
            while True:
                event = await queue.get()
                if event.id in seen:
                    continue
                seen.add(event.id)
                yield ServerSentEvent(data=event.to_json(), id=str(event.id), event="trace")
                if event.final:
                    yield _complete_event(await self.attempts.view(actor, attempt_id))
                    return
        finally:
            self.hub.unsubscribe(attempt_id, queue)

    async def resume(self, attempt_id: UUID) -> AttemptResponse:
        actor = await self.actor()
        view = await self.attempts.view(actor, attempt_id)
        if view.model_id != OMNI_MODEL_ID or view.status not in {
            AttemptStatus.RUNNING,
            AttemptStatus.OUTCOME_UNKNOWN,
        }:
            return _attempt_response(view)
        call = self.runner.resuming(self.clips, actor, attempt_id)
        if view.status is AttemptStatus.OUTCOME_UNKNOWN:
            await self._run(call)
            await self.writer.drain()
            return _attempt_response(await self.attempts.view(actor, attempt_id))
        task = self._tasks.get(attempt_id)
        if task is None or task.done():
            self._spawn(attempt_id, self._run(call))
        return _attempt_response(await self.attempts.view(actor, attempt_id))

    async def media_bytes(self, key: str) -> tuple[bytes, str]:
        key = validate_key(key)
        data = await self.media.read_bytes(key)
        return data, mimetypes.guess_type(key)[0] or "application/octet-stream"

    async def _quote(self, work: Work, brief: object) -> Call:
        """Price a brief. Quoting is free and needs no provider, whatever the mode."""
        return await self.runner.quote(work, await self.actor(), brief, mode=Mode.PLAN)

    async def _start(
        self,
        work: Work,
        brief: object,
        confirmed: Decimal,
        mode: Mode,
        *,
        background: bool = False,
    ) -> UUID:
        actor = await self.actor()
        call = self.runner.call(
            work, actor, brief, mode=mode, confirmed=confirmed, background=background
        )
        with modes.use(mode), trace.run():
            attempt_id = await self.runner.start(call)
            if attempt_id is None:
                raise RuntimeError(f"{call.node} is free work; the console runs recorded work")
            self._spawn(attempt_id, self._run(call))
        return attempt_id

    async def _keyframe_brief(self, brief: KeyframeBriefInput) -> KeyframeBrief:
        return KeyframeBrief(
            prompt=brief.prompt,
            aspect_ratio=brief.aspect_ratio,
            image_size=brief.image_size,
            references=tuple([await self._media_path(key) for key in brief.references]),
        )

    async def _clip_brief(self, brief: ClipBriefInput) -> ClipBrief:
        return ClipBrief(
            prompt=brief.prompt,
            duration_s=brief.duration_s,
            aspect_ratio=brief.aspect_ratio,
            resolution=brief.resolution,
            first_frame=await self._media_path(brief.first_frame) if brief.first_frame else None,
            references=tuple([await self._media_path(key) for key in brief.references]),
        )

    async def _media_path(self, key: str) -> Path:
        key = validate_key(key)
        if not await self.media.exists(key):
            raise NotFoundError(f"media not found: {key}")
        return (self.settings.media_root / key).resolve()

    def _spawn(self, attempt_id: UUID, coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coroutine, name=f"console-attempt-{attempt_id}")
        self._tasks[attempt_id] = task
        task.add_done_callback(lambda done: self._task_done(attempt_id, done))

    def _task_done(self, attempt_id: UUID, task: asyncio.Task[None]) -> None:
        if self._tasks.get(attempt_id) is task:
            del self._tasks[attempt_id]

    async def _run(self, call: Call) -> None:
        if call.attempt_id is not None:
            await self._guard(call.attempt_id, self.runner.run(call))

    async def _guard(self, attempt_id: UUID, operation: Coroutine[Any, Any, object]) -> None:
        actor = await self.actor()
        with trace.run(attempt_id):
            try:
                await operation
            except Exception as error:
                view = await self.attempts.view(actor, attempt_id)
                if view.status not in _TERMINAL:
                    await self.attempts.finished(
                        actor,
                        attempt_id,
                        AttemptStatus.OUTCOME_UNKNOWN,
                        message=f"{type(error).__name__}: {error}",
                    )


def _estimate_response(estimate: Estimate[Any] | None) -> EstimateResponse:
    if estimate is None:
        raise RuntimeError("the cost middleware did not price this brief")
    return EstimateResponse(
        model_id=estimate.model.id,
        model_name=estimate.model.display_name,
        request=estimate.request.model_dump(mode="json"),
        fingerprint=estimate.request.fingerprint(),
        estimated_usd=estimate.usd,
        price_versions=estimate.cost.price_versions,
    )


def _attempt_response(view: AttemptView) -> AttemptResponse:
    kind: Literal["keyframe", "clip"] = (
        "keyframe" if view.model_id == NANO_BANANA_MODEL_ID else "clip"
    )
    return AttemptResponse(
        id=view.id,
        kind=kind,
        model_id=view.model_id,
        created_at=view.created_at.isoformat(),
        request=view.request,
        background=view.background,
        simulated=view.simulated,
        status=view.status,
        provider_job_id=view.provider_job_id,
        estimated_usd=view.estimated_usd,
        actual_usd=view.actual_usd,
        output_key=view.output_key,
        output_url=f"/api/media/{view.output_key}" if view.output_key else None,
        output_sha256=view.output_sha256,
        output_bytes=view.output_bytes,
        probe=view.probe,
        validation_issues=view.validation_issues,
        error=view.error,
        seconds_to_accept=view.seconds_to_accept,
        seconds_total=view.seconds_total,
    )


def _complete_event(view: AttemptView) -> ServerSentEvent:
    return ServerSentEvent(
        data={"attempt_id": str(view.id), "status": view.status}, event="complete"
    )
