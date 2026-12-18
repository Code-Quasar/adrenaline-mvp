"""The clip service end to end, with a fake provider and a real database and media."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from adrenaline.assets.store import LocalMediaStore
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.core.ids import UserId
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.errors import OutcomeUnknownError, ProviderError
from adrenaline.foundation.google.interactions import JobUsage
from adrenaline.foundation.google.omni import JobSnapshot, JobState, OmniRequest
from adrenaline.foundation.pricing import PricingCatalog
from adrenaline.generation.omni.compiler import ClipBrief
from adrenaline.production.attempts import AttemptRecorder
from adrenaline.production.clips import ClipService
from adrenaline.production.models import AttemptStatus
from adrenaline.production.trace_store import EventWriter, TraceHub, load_events
from adrenaline.tenancy.service import TenancyService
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
        video_uri="https://files/out" if video else None,
        usage=USAGE if video else None,
        errors=() if state is not JobState.FAILED else ("13: model failed",),
    )


class FakeOmni:
    def __init__(self, clip: bytes, *, submit_error: ProviderError | None = None) -> None:
        self.clip = clip
        self.submit_error = submit_error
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


def clips_pricing() -> PricingCatalog:
    return PricingCatalog.load(ModelCatalog.load())


def service(sessions: SessionFactory, omni: FakeOmni, root: Path) -> ClipService:
    models = ModelCatalog.load()
    return ClipService(sessions, models, PricingCatalog.load(models), omni, LocalMediaStore(root))


BRIEF = ClipBrief(prompt="A blender on a desk.", duration_s=6, resolution="720p")


async def test_clip_is_generated_stored_probed_and_priced(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    clips = service(sessions, omni, tmp_path)
    estimate = clips.estimate(BRIEF, on=date(2026, 12, 18))
    assert estimate.usd == Decimal("0.417024")  # 6s x 5792 tokens x $12/1M

    attempt_id = await clips.start(actor, estimate, background=True)
    assert (await clips.get(actor, attempt_id)).status is AttemptStatus.SUBMITTING
    first = await clips.submit(actor, attempt_id)
    view = await clips.wait(actor, attempt_id, first, poll_every_s=0)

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
    clips = service(sessions, omni, tmp_path)
    attempt_id = await clips.start(actor, clips.estimate(BRIEF), background=True)
    await clips.submit(actor, attempt_id)
    with pytest.raises(ConflictError):
        await clips.submit(actor, attempt_id)
    assert omni.submits == 1


async def test_ambiguous_submit_is_recorded_not_retried(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(
        clip_bytes, submit_error=OutcomeUnknownError("gateway timeout", provider="google")
    )
    clips = service(sessions, omni, tmp_path)
    attempt_id = await clips.start(actor, clips.estimate(BRIEF), background=True)
    assert await clips.submit(actor, attempt_id) is None
    view = await clips.wait(actor, attempt_id)
    assert view.status is AttemptStatus.OUTCOME_UNKNOWN
    assert view.error == "gateway timeout"
    with pytest.raises(ConflictError):
        await clips.submit(actor, attempt_id)
    assert omni.submits == 1


async def test_unknown_outcome_is_settled_from_the_written_video(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes, submit_error=OutcomeUnknownError("timeout", provider="google"))
    clips = service(sessions, omni, tmp_path)
    attempt_id = await clips.start(actor, clips.estimate(BRIEF), background=True)
    await clips.submit(actor, attempt_id)

    # Nothing written yet: the attempt stays unknown.
    assert (await clips.reconcile(actor, attempt_id)).status is AttemptStatus.OUTCOME_UNKNOWN

    omni.outputs = ["gs://test-bucket/outputs/ws/a/1.mp4"]
    view = await clips.reconcile(actor, attempt_id)
    assert view.status is AttemptStatus.SUCCEEDED
    assert view.output_key is not None
    assert (tmp_path / view.output_key).read_bytes() == clip_bytes
    assert view.error is None
    assert view.actual_usd is None  # billed usage was in the lost reply
    assert omni.submits == 1


async def test_provider_failure_is_recorded(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    omni = FakeOmni(clip_bytes)
    omni.polls = [snapshot(JobState.FAILED)]
    clips = service(sessions, omni, tmp_path)
    attempt_id = await clips.start(actor, clips.estimate(BRIEF), background=True)
    view = await clips.wait(
        actor, attempt_id, await clips.submit(actor, attempt_id), poll_every_s=0
    )
    assert view.status is AttemptStatus.FAILED
    assert view.error == "13: model failed"


async def test_attempts_are_private_to_their_workspace(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    clips = service(sessions, FakeOmni(clip_bytes), tmp_path)
    attempt_id = await clips.start(actor, clips.estimate(BRIEF), background=True)
    stranger = await TenancyService(sessions).create_workspace(UserId(uuid4()), "Other")
    with pytest.raises(NotFoundError):
        await clips.get(stranger, attempt_id)


async def test_a_run_is_traced_layer_by_layer_and_saved(
    sessions: SessionFactory, actor: Actor, clip_bytes: bytes, tmp_path: Path
) -> None:
    writer, hub = EventWriter(sessions), TraceHub()
    trace.add_sink(writer)
    trace.add_sink(hub)
    try:
        clips = service(sessions, FakeOmni(clip_bytes), tmp_path)
        with trace.run():
            estimate = clips.estimate(BRIEF)
            attempt_id = await clips.start(actor, estimate, background=True)
            live = hub.subscribe(attempt_id)
            snapshot = await clips.submit(actor, attempt_id)
            await clips.wait(actor, attempt_id, snapshot, poll_every_s=0)
        await writer.drain()
    finally:
        trace.remove_sink(writer)
        trace.remove_sink(hub)

    saved = await load_events(
        sessions, AttemptRecorder(sessions, clips_pricing()), actor, attempt_id
    )
    layers = [e.layer for e in saved if e.status != "start"]
    # Compiled and priced before the attempt existed, then kept with it.
    assert layers[:3] == ["compiler", "pricing", "attempt"]
    for layer in ("store", "media"):
        assert layer in layers
    assert saved[-1].final
    assert saved[-1].name == "succeeded"
    assert all(e.attempt_id == attempt_id for e in saved)
    assert live.qsize() > 0  # watchers got them live too
