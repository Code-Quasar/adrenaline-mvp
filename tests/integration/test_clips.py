"""The clip service end to end, with a fake provider and a real database and media."""

import asyncio
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from adrenaline.core import trace
from adrenaline.core.actor import Actor, Role
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.core.ids import UserId, WorkspaceId
from adrenaline.kernel.chain import Call
from adrenaline.kernel.contract import CostClass
from adrenaline.make.video.capability import VideoStep
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.middleware.ledger.models import AttemptStatus
from adrenaline.middleware.ledger.trace_store import EventWriter, TraceHub, load_events
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import JobUsage, ModelCatalog
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.generation.capability import JobSnapshot, JobState, MediaKind, Rendered
from adrenaline.platform.providers.errors import (
    OutcomeUnknownError,
    ProviderError,
    RateLimitedError,
)
from adrenaline.platform.providers.google.omni import OmniRequest
from adrenaline.platform.tenancy.service import TenancyService
from tests.harness import Harness
from tests.media import ffmpeg_available, make_clip

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="needs ffmpeg and ffprobe")

USAGE = JobUsage(
    input_tokens=50, output_tokens_by_modality={"video": 34752}, total_output_tokens=34752
)


def snapshot(state: JobState, *, video: bool = False, job_id: str = "v1_job") -> JobSnapshot:
    return JobSnapshot(
        job_id=job_id,
        state=state,
        provider_status=state.value,
        output_uri="https://files/out" if video else None,
        usage=USAGE if video else None,
        errors=() if state is not JobState.FAILED else ("13: model failed",),
    )


class FakeOmni:
    def __init__(
        self,
        clip: bytes,
        *,
        submit_error: ProviderError | None = None,
        refusals: int = 0,
        hang: bool = False,
    ) -> None:
        self.hang = hang  # the reply never comes, as when the connection is dropped
        self.clip = clip
        self.submit_error = submit_error
        self.refusals = refusals  # submits refused with a 429 before one is accepted
        self.polls = [snapshot(JobState.RUNNING), snapshot(JobState.SUCCEEDED, video=True)]
        self.submits = 0
        self.outputs: list[str] = []
        self.job_id = f"v1_{uuid4().hex}"  # job ids are unique across attempts

    async def upload_image(self, path: Path, *, sha256: str, mime_type: str) -> str:
        return f"gs://test-bucket/inputs/{sha256}"

    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        output_key: str,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot:
        self.submits += 1
        if self.hang:
            await asyncio.Event().wait()
        if self.refusals:
            self.refusals -= 1
            raise RateLimitedError("429 quota exceeded", provider="google")
        if self.submit_error:
            raise self.submit_error
        return snapshot(JobState.RUNNING, job_id=self.job_id)

    async def poll(self, job_id: str) -> JobSnapshot:
        return self.polls.pop(0)

    async def find_outputs(self, output_key: str) -> list[str]:
        return self.outputs

    async def download(self, video_uri: str) -> bytes:
        return self.clip


@pytest.fixture
async def actor(sessions: SessionFactory) -> Actor:
    return await TenancyService(sessions).create_workspace(UserId(uuid4()), "Lab")


@pytest.fixture(scope="module")
def clip_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("clip") / "c.mp4"
    return make_clip(path, seconds=6, width=360, height=640).read_bytes()


def service(omni: FakeOmni, root: Path) -> VideoStep:
    return VideoStep(ModelCatalog.load(), omni, LocalMediaStore(root), poll_every_s=0)


BRIEF = ClipBrief(prompt="A blender on a desk.", duration_s=6, resolution="720p")


async def test_clip_is_generated_stored_probed_and_priced(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    chain = Harness(sessions)
    call = await chain.start(service(omni, tmp_path), actor, BRIEF, background=True)
    assert call.estimate.usd == Decimal("0.417024")  # 6s x 5792 tokens x $12/1M
    assert (await chain.view(call)).status is AttemptStatus.SUBMITTING

    view = await chain.run(call)

    assert view.status is AttemptStatus.SUCCEEDED
    assert view.provider_job_id == omni.job_id
    assert view.validation_issues == []
    assert view.actual_usd == Decimal("0.417099")  # + 50 input tokens at $1.50/1M
    assert view.output_key is not None
    assert (tmp_path / view.output_key).read_bytes() == clip_bytes


async def test_a_started_attempt_is_never_submitted_twice(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    chain = Harness(sessions)
    call = await chain.start(service(omni, tmp_path), actor, BRIEF, background=True)
    await chain.run(call)
    with pytest.raises(ConflictError):
        await chain.run(call)
    assert omni.submits == 1


async def test_ambiguous_submit_is_recorded_not_retried(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(
        clip_bytes, submit_error=OutcomeUnknownError("gateway timeout", provider="google")
    )
    chain = Harness(sessions)
    call = await chain.start(service(omni, tmp_path), actor, BRIEF, background=True)
    view = await chain.run(call)
    assert view.status is AttemptStatus.OUTCOME_UNKNOWN
    assert view.error == "gateway timeout"
    with pytest.raises(ConflictError):
        await chain.run(call)
    assert omni.submits == 1


async def test_unknown_outcome_is_settled_from_the_written_video(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes, submit_error=OutcomeUnknownError("timeout", provider="google"))
    clips = service(omni, tmp_path)
    chain = Harness(sessions)
    call = await chain.start(clips, actor, BRIEF, background=True)
    await chain.run(call)
    assert call.attempt_id is not None

    # Nothing written yet: the attempt stays unknown.
    view = await chain.resume(clips, actor, call.attempt_id)
    assert view.status is AttemptStatus.OUTCOME_UNKNOWN

    omni.outputs = ["gs://test-bucket/outputs/ws/a/1.mp4"]
    view = await chain.resume(clips, actor, call.attempt_id)
    assert view.status is AttemptStatus.SUCCEEDED
    assert view.output_key is not None
    assert (tmp_path / view.output_key).read_bytes() == clip_bytes
    assert view.actual_usd is None  # billed usage was in the lost reply
    assert omni.submits == 1


async def test_a_running_clip_is_picked_back_up(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    clips = service(omni, tmp_path)
    clips.wait_timeout_s = 0  # give up after the first poll: the job is still running
    chain = Harness(sessions)
    call = await chain.start(clips, actor, BRIEF, background=True)
    view = await chain.run(call)
    assert view.status is AttemptStatus.RUNNING
    assert call.attempt_id is not None

    clips.wait_timeout_s = 60
    view = await chain.resume(clips, actor, call.attempt_id)
    assert view.status is AttemptStatus.SUCCEEDED
    assert omni.submits == 1


async def test_provider_failure_is_recorded(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    omni.polls = [snapshot(JobState.FAILED)]
    chain = Harness(sessions)
    call = await chain.start(service(omni, tmp_path), actor, BRIEF, background=True)
    view = await chain.run(call)
    assert view.status is AttemptStatus.FAILED
    assert view.error == "13: model failed"


async def test_attempts_are_private_to_their_workspace(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    chain = Harness(sessions)
    call = await chain.start(service(FakeOmni(clip_bytes), tmp_path), actor, BRIEF)
    assert call.attempt_id is not None
    stranger = await TenancyService(sessions).create_workspace(UserId(uuid4()), "Other")
    with pytest.raises(NotFoundError):
        await chain.recorder.view(stranger, call.attempt_id)


async def test_a_run_is_traced_middleware_by_middleware_and_saved(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    writer, hub = EventWriter(sessions), TraceHub()
    trace.add_sink(writer)
    trace.add_sink(hub)
    chain = Harness(sessions)
    try:
        with trace.run():
            call = await chain.start(service(FakeOmni(clip_bytes), tmp_path), actor, BRIEF)
            assert call.attempt_id is not None
            live = hub.subscribe(call.attempt_id)
            await chain.run(call)
        await writer.drain()
    finally:
        trace.remove_sink(writer)
        trace.remove_sink(hub)

    saved = await load_events(sessions, chain.recorder, actor, call.attempt_id)
    layers = [e.layer for e in saved if e.status != "start"]
    # Scoped, compiled, priced and approved before the attempt existed, then kept with it.
    assert layers[:5] == ["scope", "compiler", "pricing", "approval", "attempt"]
    for layer in ("store", "media"):
        assert layer in layers
    assert saved[-1].final
    assert saved[-1].name == "succeeded"
    assert all(e.attempt_id == call.attempt_id for e in saved)
    assert live.qsize() > 0  # watchers got them live too


async def test_the_step_returns_the_stored_clip(clip_bytes: bytes, tmp_path: Path) -> None:
    step = service(FakeOmni(clip_bytes), tmp_path)
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    call = Call(node="make.video", work=step, actor=actor, cost=CostClass.PAID)
    call.attempt_id = uuid4()
    call.request = step.quote(BRIEF).request.model_dump(mode="json")

    rendered = (await step.send(call)).value

    assert isinstance(rendered, Rendered)
    assert rendered.kind is MediaKind.VIDEO
    assert (rendered.width, rendered.height) == (360, 640)
    assert rendered.duration_s == pytest.approx(6, abs=0.1)
    assert rendered.attempt_id == call.attempt_id


def a_call(step: VideoStep) -> Call:
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    call = Call(node="make.video", work=step, actor=actor, cost=CostClass.PAID)
    call.attempt_id = uuid4()
    call.request = step.quote(BRIEF).request.model_dump(mode="json")
    return call


async def test_a_refused_submit_waits_and_is_sent_again(clip_bytes: bytes, tmp_path: Path) -> None:
    omni = FakeOmni(clip_bytes, refusals=2)
    step = service(omni, tmp_path)
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    step.sleep = wait
    rendered = (await step.send(a_call(step))).value

    assert isinstance(rendered, Rendered)
    assert omni.submits == 3
    assert waits == [30.0, 60.0]


async def test_submits_keep_under_the_models_requests_per_minute(
    clip_bytes: bytes, tmp_path: Path
) -> None:
    step = service(FakeOmni(clip_bytes), tmp_path)
    model = ModelCatalog.load().get(step.model_id)
    assert model.requests_per_minute == 3
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        raise TimeoutError  # stop at the first wait

    step.sleep = wait
    for _ in range(3):
        await step._pace(model)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(TimeoutError):
        await step._pace(model)  # pyright: ignore[reportPrivateUsage]
    assert len(waits) == 1
    assert 59 < waits[0] <= 60.5


async def test_a_clip_whose_reply_is_lost_is_taken_from_its_output(
    clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes, hang=True)
    omni.outputs = ["gs://test-bucket/outputs/x/1.mp4"]
    step = service(omni, tmp_path)
    step.settle_after_s = 0
    step.settle_every_s = 0.01

    outcome = await asyncio.wait_for(step.send(a_call(step)), timeout=10)

    assert isinstance(outcome.value, Rendered)
    assert outcome.usage is None  # billed, but the reply with its usage never came
    assert omni.submits == 1
