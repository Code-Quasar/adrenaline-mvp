"""Media generation as engine steps: a model makes an image or a clip.

`MediaStep` is the kind of step for a feature whose work is one model call that
returns a file: it compiles the brief for its model, prices it from the
catalog, stores and probes what came back and returns it as `Rendered`.
`JobStep` adds what long jobs need: submit once, follow the job, pick it back
up after a restart, and settle a submit whose reply was lost. A feature
supplies only its model, its compiler and the calls to its provider.
"""

import asyncio
import contextlib
import tempfile
import time
from abc import abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import ClassVar, cast
from uuid import UUID

from pydantic import Field

from adrenaline.core import trace
from adrenaline.kernel.chain import Call, Outcome, OutcomeStatus
from adrenaline.kernel.contract import FrozenRequest, FrozenSchema, MediaKey
from adrenaline.kernel.step import Step
from adrenaline.platform.assets.capability import MediaStore
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    JobUsage,
    ModelCatalog,
    ModelSpec,
    Quote,
)
from adrenaline.platform.media.capability import Expectation, probe, probe_image
from adrenaline.platform.providers.errors import ProviderError, RateLimitedError


class MediaKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"


class Rendered(FrozenSchema):
    """A file a model made, as it was stored and measured. What a media step returns."""

    key: MediaKey
    kind: MediaKind
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    duration_s: float | None = Field(default=None, gt=0, description="Video only.")
    has_audio: bool = False
    attempt_id: UUID | None = Field(default=None, description="The ledger attempt that made it.")
    simulated: bool = False


@dataclass(frozen=True, slots=True)
class StandIn:
    """A placeholder file for plan mode: the right shape, clearly not the real thing."""

    data: bytes
    extension: str
    width: int
    height: int
    kind: MediaKind = MediaKind.IMAGE
    duration_s: float | None = None


class MediaStep[B, Q: FrozenRequest](Step[B, Rendered]):
    """A step whose work is a model making one file from a compiled `Q` request."""

    model_id: ClassVar[str]
    request_type: ClassVar[type[FrozenRequest]]

    def __init__(self, models: ModelCatalog, media: MediaStore, *, live: bool) -> None:
        self._models = models
        self._media = media
        self.live = live
        # At most the model's `max_concurrency` calls in flight at once: a provider refuses
        # more (Google counts concurrent generations per project).
        self._slots: dict[str, asyncio.Semaphore] = {}

    async def send(self, call: Call) -> Outcome:
        reused = call.facts.get("reused")
        if isinstance(reused, str):
            return await self._reuse(call, reused)
        model = self._models.get(call.model_id or self.model_id)
        slot = self._slots.setdefault(model.id, asyncio.Semaphore(model.max_concurrency))
        async with slot:
            return await super().send(call)

    async def _reuse(self, call: Call, key: str) -> Outcome:
        """An identical request already paid for: its stored file, measured again, at no cost."""
        extension = Path(key).suffix
        kind = MediaKind.VIDEO if extension in (".mp4", ".mov", ".webm") else MediaKind.IMAGE
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / f"reused{extension}"
            local.write_bytes(await self._media.read_bytes(key))
            if kind is MediaKind.IMAGE:
                facts = await probe_image(local)
                duration_s, has_audio = None, False
            else:
                video = await probe(local)
                facts, duration_s, has_audio = video, video.duration_s, video.has_audio
        rendered = Rendered(
            key=key,
            kind=kind,
            width=facts.width,
            height=facts.height,
            duration_s=duration_s,
            has_audio=has_audio,
            attempt_id=call.attempt_id,
        )
        return Outcome(OutcomeStatus.SUCCEEDED, probe=facts, value=rendered)

    @abstractmethod
    def compile(self, brief: B, model: ModelSpec) -> Q:
        """Turn the brief into exactly what the model receives."""

    @abstractmethod
    def units(self, model: ModelSpec, request: Q) -> Mapping[BillingUnit, int]:
        """The billable units the request is expected to use."""

    @abstractmethod
    def expectation(self, request: Q) -> Expectation:
        """What the output should measure, for the quality check."""

    async def stand_in(self, request: Q) -> StandIn | None:
        """A placeholder file for plan mode. None: simulate without a file."""
        return None

    def quote(self, brief: B) -> Quote[Q]:
        model = self._models.get(self.model_id)
        request = self.compile(brief, model)
        return Quote(model, request, self.units(model, request))

    def request(self, call: Call) -> Q:
        """The request as the ledger recorded it: the work sends exactly this."""
        return cast(Q, self.request_type.model_validate(call.request))

    def expect(self, call: Call) -> Expectation:
        return self.expectation(self.request(call))

    async def simulate(self, call: Call) -> Outcome:
        """Plan mode: store a placeholder of the right shape if there is one; send nothing."""
        made = await self.stand_in(self.request(call))
        if made is None:
            return Outcome(OutcomeStatus.SUCCEEDED)
        stored = await self._media.put_bytes(self.output_key(call, made.extension), made.data)
        rendered = Rendered(
            key=stored.key,
            kind=made.kind,
            width=made.width,
            height=made.height,
            duration_s=made.duration_s,
            has_audio=made.kind is MediaKind.VIDEO,
            attempt_id=call.attempt_id,
            simulated=True,
        )
        facts = {"width": made.width, "height": made.height, "placeholder": True}
        return Outcome(OutcomeStatus.SUCCEEDED, stored=stored, probe=facts, value=rendered)

    async def store(
        self, call: Call, data: bytes, extension: str, kind: MediaKind, usage: JobUsage | None
    ) -> Outcome:
        """Save what the model made, measure it, and return it as `Rendered`."""
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / f"output{extension}"
            local.write_bytes(data)
            if kind is MediaKind.IMAGE:
                facts = await probe_image(local)
                duration_s, has_audio = None, False
            else:
                video = await probe(local)
                facts, duration_s, has_audio = video, video.duration_s, video.has_audio
            stored = await self._media.put_file(self.output_key(call, extension), local)
        rendered = Rendered(
            key=stored.key,
            kind=kind,
            width=facts.width,
            height=facts.height,
            duration_s=duration_s,
            has_audio=has_audio,
            attempt_id=call.attempt_id,
        )
        return Outcome(
            OutcomeStatus.SUCCEEDED, stored=stored, probe=facts, usage=usage, value=rendered
        )


class JobState(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class JobSnapshot:
    """A long job as its provider reports it, in provider-neutral terms."""

    job_id: str
    state: JobState
    provider_status: str
    output_uri: str | None
    usage: JobUsage | None
    errors: tuple[str, ...]


# Attempt statuses as the ledger records them, read back when resuming.
# How long a refused submit waits before it is sent again: a per-minute quota clears in one.
RATE_LIMIT_WAITS_S = (30.0, 60.0, 60.0)
# No clip is done sooner than this; after it, a waiting submit looks for its output.
SETTLE_AFTER_S = 40.0
SETTLE_EVERY_S = 15.0
_RUNNING = "running"
_OUTCOME_UNKNOWN = "outcome_unknown"


class JobStep[B, Q: FrozenRequest](MediaStep[B, Q]):
    """A media step whose model runs as a long job: submitted once, followed, resumable."""

    kind: ClassVar[MediaKind] = MediaKind.VIDEO
    extension: ClassVar[str] = ".mp4"

    def __init__(
        self,
        models: ModelCatalog,
        media: MediaStore,
        *,
        live: bool,
        poll_every_s: float = 5.0,
        wait_timeout_s: float = 1200.0,
    ) -> None:
        super().__init__(models, media, live=live)
        self.poll_every_s = poll_every_s
        self.wait_timeout_s = wait_timeout_s
        self.sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
        # While a submit waits for its reply, look for its output this often, from this long.
        self.settle_after_s = SETTLE_AFTER_S
        self.settle_every_s = SETTLE_EVERY_S
        # When each model's recent submits started, to keep under its requests per minute.
        self._sent: dict[str, deque[float]] = {}

    async def _pace(self, model: ModelSpec) -> None:
        """Wait until one more submit fits in the model's requests per minute."""
        if model.requests_per_minute is None:
            return
        sent = self._sent.setdefault(model.id, deque())
        while True:
            now = time.monotonic()
            while sent and now - sent[0] >= 60:
                sent.popleft()
            if len(sent) < model.requests_per_minute:
                sent.append(now)
                return
            await self.sleep(60 - (now - sent[0]) + 0.5)

    @abstractmethod
    async def submit(self, call: Call, request: Q) -> JobSnapshot:
        """Start the job. Called once per attempt; an ambiguous submit is never repeated."""

    @abstractmethod
    async def poll(self, job_id: str) -> JobSnapshot: ...

    @abstractmethod
    async def find_outputs(self, call: Call) -> list[str]:
        """What the job wrote for this attempt, to settle a submit whose reply was lost."""

    @abstractmethod
    async def download(self, uri: str) -> bytes: ...

    async def perform(self, call: Call) -> Outcome:
        model = self._models.get(call.model_id or self.model_id)
        request = self.request(call)
        for wait_s in (*RATE_LIMIT_WAITS_S, None):
            await self._pace(model)
            try:
                submitted = await self._submit_watching(call, request)
                if isinstance(submitted, Outcome):
                    return submitted  # its output appeared before the reply did
                snapshot = submitted
                break
            except RateLimitedError as error:
                # Refused before any work: nothing was made or billed, so sending again is safe.
                if wait_s is None:
                    raise
                delay = max(wait_s, error.retry_after_s or 0)
                trace.event("engine", "rate limited", model=model.id, retry_in_s=delay)
                await self.sleep(delay)
        else:  # pragma: no cover - the loop always breaks or raises
            raise AssertionError("unreachable")
        await call.accept(snapshot.job_id)
        return await self._follow(call, snapshot)

    async def _submit_watching(self, call: Call, request: Q) -> JobSnapshot | Outcome:
        """Submit, and while the reply is awaited, look for the output itself.

        The create call can stay open until the job is done, and a connection
        idle that long may be dropped on the way without either end noticing:
        the job finishes and writes its output, and the reply never comes. So
        once a job could be done, its output folder is checked as it runs, and
        an output found there settles the attempt (its billed usage unknown).
        """
        submit = asyncio.create_task(self.submit(call, request))
        started = time.monotonic()
        try:
            while True:
                done, _ = await asyncio.wait({submit}, timeout=self.settle_every_s)
                if done:
                    return submit.result()
                if time.monotonic() - started < self.settle_after_s:
                    continue
                try:
                    outputs = await self.find_outputs(call)
                except ProviderError:
                    continue  # a failed look changes nothing; look again
                if outputs:
                    waited = round(time.monotonic() - started)
                    trace.event("engine", "output found before the reply", waited_s=waited)
                    return await self._download(call, sorted(outputs)[0], None)
        finally:
            if not submit.done():
                submit.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await submit

    async def resume(self, call: Call) -> Outcome:
        """Pick a job back up: follow a running one, or settle an unknown one. Never resend."""
        if call.recorded_status == _OUTCOME_UNKNOWN:
            return await self._reconcile(call)
        if call.recorded_status == _RUNNING and call.job_id:
            return await self._follow(call, None)
        return Outcome(OutcomeStatus.UNCHANGED)

    async def _follow(self, call: Call, snapshot: JobSnapshot | None) -> Outcome:
        """Poll until the job ends. A job still running at the deadline stays resumable."""
        if call.job_id is None:
            return Outcome(OutcomeStatus.UNCHANGED)
        deadline = time.monotonic() + self.wait_timeout_s
        while snapshot is None or snapshot.state is JobState.RUNNING:
            if snapshot is not None:
                if time.monotonic() > deadline:
                    trace.event("engine", "still running", final=True, waited_s=self.wait_timeout_s)
                    return Outcome(OutcomeStatus.RUNNING)
                trace.event("engine", "waiting", seconds=self.poll_every_s)
                await asyncio.sleep(self.poll_every_s)
            try:
                snapshot = await self.poll(call.job_id)
            except ProviderError:
                if time.monotonic() > deadline:
                    raise
                snapshot = None  # transient read failure; the job is unaffected
                await asyncio.sleep(self.poll_every_s)
        if snapshot.state is JobState.SUCCEEDED:
            if snapshot.output_uri is None:
                message = "; ".join(snapshot.errors) or "completed without an output"
                return Outcome(OutcomeStatus.FAILED, message=message, usage=snapshot.usage)
            return await self._download(call, snapshot.output_uri, snapshot.usage)
        status = (
            OutcomeStatus.CANCELLED
            if snapshot.state is JobState.CANCELLED
            else OutcomeStatus.FAILED
        )
        message = "; ".join(snapshot.errors) or f"provider status {snapshot.provider_status}"
        return Outcome(status, message=message, usage=snapshot.usage)

    async def _reconcile(self, call: Call) -> Outcome:
        """Settle an unknown attempt from what the provider actually wrote.

        If the output exists, the job ran: store it. Its billed usage is unknown
        (the reply was lost), so no actual cost is recorded. If nothing is
        there yet, the attempt stays unknown.
        """
        outputs = await self.find_outputs(call)
        if not outputs:
            trace.event("engine", "no output yet", final=True, attempt_status=call.recorded_status)
            return Outcome(OutcomeStatus.UNCHANGED)
        return await self._download(call, sorted(outputs)[0], None)

    async def _download(self, call: Call, uri: str, usage: JobUsage | None) -> Outcome:
        outcome = await self.store(call, await self.download(uri), self.extension, self.kind, usage)
        self._check(outcome)
        return outcome
