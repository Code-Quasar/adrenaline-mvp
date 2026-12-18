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

from adrenaline.assets.store import MediaStore, StoredObject, validate_key
from adrenaline.bootstrap import EngineRoom
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.core.ids import new_id
from adrenaline.core.settings import Settings
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ImageLimits, ModelCatalog, VideoLimits
from adrenaline.foundation.google.nano_banana import NanoBananaAdapter
from adrenaline.foundation.google.omni import OmniAdapter
from adrenaline.foundation.pricing import (
    PricingCatalog,
    image_output_usage,
    video_output_usage,
)
from adrenaline.generation.nano_banana.compiler import KeyframeBrief, compile_keyframe
from adrenaline.generation.omni.compiler import ClipBrief, compile_clip
from adrenaline.production.attempts import AttemptRecorder, AttemptView, Estimate, today
from adrenaline.production.clips import OMNI_MODEL_ID, ClipService
from adrenaline.production.keyframes import NANO_BANANA_MODEL_ID, KeyframeService
from adrenaline.production.models import AttemptStatus
from adrenaline.production.trace_store import EventWriter, TraceHub, load_events
from adrenaline.tenancy.lab import lab_actor
from adrenaline.tenancy.service import TenancyService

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


class ProviderUnavailableError(RuntimeError):
    pass


class SpendLimitError(ValueError):
    pass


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
        pricing: PricingCatalog,
        media: MediaStore,
        tenancy: TenancyService,
        keyframes: KeyframeService | None,
        clips: ClipService | None,
    ) -> None:
        self.settings = settings
        self.sessions = sessions
        self.models = models
        self.pricing = pricing
        self.media = media
        self.tenancy = tenancy
        self.keyframes = keyframes
        self.clips = clips
        self.attempts = AttemptRecorder(sessions, pricing)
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
                entry.model_dump(mode="json", by_alias=True) for entry in self.pricing.entries
            ],
        }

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
        estimate = await self._estimate_keyframe(brief)
        return _estimate_response(estimate)

    async def estimate_clip(self, brief: ClipBriefInput) -> EstimateResponse:
        estimate = await self._estimate_clip(brief)
        return _estimate_response(estimate)

    async def start_keyframe(self, brief: KeyframeBriefInput, confirmed: Decimal) -> UUID:
        service = self._keyframes()
        actor = await self.actor()
        with trace.run():
            estimate = service.estimate(await self._keyframe_brief(brief))
            self._authorize(confirmed, estimate.usd)
            attempt_id = await service.start(actor, estimate)
        self._spawn(attempt_id, self._run_keyframe(attempt_id))
        return attempt_id

    async def start_clip(self, brief: ClipBriefInput, confirmed: Decimal) -> UUID:
        service = self._clips()
        actor = await self.actor()
        with trace.run():
            estimate = service.estimate(await self._clip_brief(brief))
            self._authorize(confirmed, estimate.usd)
            attempt_id = await service.start(actor, estimate, background=brief.background)
        self._spawn(attempt_id, self._run_clip(attempt_id))
        return attempt_id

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
        if view.status is AttemptStatus.OUTCOME_UNKNOWN:
            await self._resume_clip(attempt_id)
            await self.writer.drain()
            return _attempt_response(await self.attempts.view(actor, attempt_id))
        task = self._tasks.get(attempt_id)
        if task is None or task.done():
            self._spawn(attempt_id, self._resume_clip(attempt_id))
        return _attempt_response(await self.attempts.view(actor, attempt_id))

    async def media_bytes(self, key: str) -> tuple[bytes, str]:
        key = validate_key(key)
        data = await self.media.read_bytes(key)
        return data, mimetypes.guess_type(key)[0] or "application/octet-stream"

    def _authorize(self, confirmed: Decimal, estimated: Decimal) -> None:
        if confirmed != estimated:
            raise ConflictError(
                f"confirmed amount ${confirmed} no longer matches estimate ${estimated}"
            )
        if estimated > self.settings.console_max_usd:
            raise SpendLimitError(
                f"estimate ${estimated} exceeds console cap ${self.settings.console_max_usd}"
            )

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

    async def _estimate_keyframe(self, brief: KeyframeBriefInput) -> Estimate[Any]:
        if self.keyframes is not None:
            return self.keyframes.estimate(await self._keyframe_brief(brief))
        model = self.models.get(NANO_BANANA_MODEL_ID)
        request = compile_keyframe(await self._keyframe_brief(brief), model)
        cost = self.pricing.cost(model.id, image_output_usage(model, request.image_size), today())
        return Estimate(model=model, request=request, cost=cost)

    async def _estimate_clip(self, brief: ClipBriefInput) -> Estimate[Any]:
        if self.clips is not None:
            return self.clips.estimate(await self._clip_brief(brief))
        model = self.models.get(OMNI_MODEL_ID)
        request = compile_clip(await self._clip_brief(brief), model)
        cost = self.pricing.cost(
            model.id,
            video_output_usage(model, request.duration_s, request.resolution),
            today(),
        )
        return Estimate(model=model, request=request, cost=cost)

    def _keyframes(self) -> KeyframeService:
        if self.keyframes is None:
            raise ProviderUnavailableError(
                "Google generation is not configured; set the GCP project and bucket"
            )
        return self.keyframes

    def _clips(self) -> ClipService:
        if self.clips is None:
            raise ProviderUnavailableError(
                "Google generation is not configured; set the GCP project and bucket"
            )
        return self.clips

    def _spawn(self, attempt_id: UUID, coroutine: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(coroutine, name=f"console-attempt-{attempt_id}")
        self._tasks[attempt_id] = task
        task.add_done_callback(lambda done: self._task_done(attempt_id, done))

    def _task_done(self, attempt_id: UUID, task: asyncio.Task[None]) -> None:
        if self._tasks.get(attempt_id) is task:
            del self._tasks[attempt_id]

    async def _run_keyframe(self, attempt_id: UUID) -> None:
        service = self._keyframes()
        await self._guard(attempt_id, service.run(await self.actor(), attempt_id))

    async def _run_clip(self, attempt_id: UUID) -> None:
        service = self._clips()

        async def run() -> None:
            actor = await self.actor()
            snapshot = await service.submit(actor, attempt_id)
            await service.wait(actor, attempt_id, snapshot)

        await self._guard(attempt_id, run())

    async def _resume_clip(self, attempt_id: UUID) -> None:
        service = self._clips()

        async def resume() -> None:
            actor = await self.actor()
            view = await service.get(actor, attempt_id)
            if view.status is AttemptStatus.OUTCOME_UNKNOWN:
                await service.reconcile(actor, attempt_id)
            else:
                await service.wait(actor, attempt_id)

        await self._guard(attempt_id, resume())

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


def build_console(room: EngineRoom) -> Console:
    keyframes = clips = None
    if room.google is not None:
        keyframes = KeyframeService(
            room.sessions,
            room.models,
            room.pricing,
            NanoBananaAdapter(room.google),
            room.media,
        )
        clips = ClipService(
            room.sessions,
            room.models,
            room.pricing,
            OmniAdapter(room.google),
            room.media,
        )
    return Console(
        settings=room.settings,
        sessions=room.sessions,
        models=room.models,
        pricing=room.pricing,
        media=room.media,
        tenancy=room.tenancy,
        keyframes=keyframes,
        clips=clips,
    )


def _estimate_response(estimate: Estimate[Any]) -> EstimateResponse:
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
