"""Engine Console API safety rules and a complete fake generation."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast
from uuid import uuid4

import httpx
import pytest

from adrenaline.core.settings import Settings
from adrenaline.make.image.capability import ImageStep
from adrenaline.make.video.capability import VideoStep
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import JobUsage, ModelCatalog
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.generation.capability import JobSnapshot
from adrenaline.platform.providers.google.nano_banana import ImageRequest, ImageResult
from adrenaline.platform.providers.google.omni import OmniRequest
from adrenaline.platform.tenancy.service import TenancyService
from adrenaline.studio.api.app import create_app
from adrenaline.studio.api.console import Console
from tests.harness import Harness
from tests.media import ffmpeg_available, make_image

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="needs ffmpeg and ffprobe")


class FakeNano:
    def __init__(self, image: bytes) -> None:
        self.image = image
        self.calls = 0

    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult:
        self.calls += 1
        return ImageResult(
            job_id=f"image_{uuid4().hex}",
            provider_status="completed",
            image=self.image,
            mime_type="image/png",
            usage=JobUsage(
                input_tokens=10,
                output_tokens_by_modality={"image": 1680},
                total_output_tokens=1680,
            ),
            explanation=None,
        )


class CrashingNano(FakeNano):
    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult:
        self.calls += 1
        raise RuntimeError("worker disappeared")


class UnusedOmni:
    async def upload_image(self, path: Path, *, sha256: str, mime_type: str) -> str:
        raise AssertionError("not called")

    async def submit(
        self,
        request: OmniRequest,
        image_uris: dict[str, str],
        *,
        output_key: str,
        background: bool,
        timeout_s: float,
    ) -> JobSnapshot:
        raise AssertionError("not called")

    async def poll(self, job_id: str) -> JobSnapshot:
        raise AssertionError("not called")

    async def find_outputs(self, output_key: str) -> list[str]:
        return []

    async def download(self, video_uri: str) -> bytes:
        raise AssertionError("not called")


def _settings(root: Path) -> Settings:
    return Settings.model_validate(
        {
            "database_url": "postgresql+psycopg://test:test@127.0.0.1:1/not-used",
            "media_root": root,
            "skills_root": Path("skills"),
        }
    )


def _console(
    sessions: SessionFactory,
    root: Path,
    nano: FakeNano | None,
    *,
    provider_available: bool = True,
) -> Console:
    models = ModelCatalog.load()
    media = LocalMediaStore(root)
    chain = Harness(sessions)
    images = nano if provider_available and nano is not None else None
    omni = UnusedOmni() if provider_available else None
    return Console(
        settings=_settings(root),
        sessions=sessions,
        models=models,
        cost=chain.cost,
        attempts=chain.recorder,
        runner=chain.runner,
        media=media,
        tenancy=TenancyService(sessions),
        keyframes=ImageStep(models, images, media),
        clips=VideoStep(models, omni, media),
    )


@asynccontextmanager
async def _client(console: Console) -> AsyncGenerator[httpx.AsyncClient]:
    await console.start()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(console)), base_url="http://console"
        ) as client:
            yield client
    finally:
        await console.aclose()


async def _finished(client: httpx.AsyncClient, attempt_id: str) -> dict[str, object]:
    for _ in range(100):
        response = await client.get(f"/api/attempts/{attempt_id}")
        body: dict[str, object] = response.json()
        if body["status"] not in {"submitting", "running"}:
            return body
        await asyncio.sleep(0.01)
    raise AssertionError("attempt did not finish")


@pytest.fixture(scope="module")
def png(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("api-image") / "image.png"
    return make_image(path, width=1536, height=2752).read_bytes()


async def test_fake_keyframe_run_and_finished_event_replay(
    sessions: SessionFactory, tmp_path: Path, png: bytes
) -> None:
    nano = FakeNano(png)
    console = _console(sessions, tmp_path, nano)
    async with _client(console) as client:
        brief = {"prompt": "A presenter holding the product."}
        estimate = await client.post("/api/keyframes/estimate", json=brief)
        assert estimate.status_code == 200
        usd = estimate.json()["estimated_usd"]

        started = await client.post("/api/keyframes", json={"brief": brief, "confirmed_usd": usd})
        assert started.status_code == 202
        attempt_id = started.json()["attempt_id"]
        result = await _finished(client, attempt_id)

        assert result["status"] == "succeeded"
        assert result["output_url"]
        assert nano.calls == 1
        media = await client.get(str(result["output_url"]))
        assert media.content == png

        replay = await client.get(f"/api/attempts/{attempt_id}/events")
        assert replay.status_code == 200
        assert "event: trace" in replay.text
        assert "event: complete" in replay.text
        assert '"final":true' in replay.text.replace(" ", "")


async def test_generate_rejects_a_stale_confirmation(
    sessions: SessionFactory, tmp_path: Path, png: bytes
) -> None:
    console = _console(sessions, tmp_path, FakeNano(png))
    async with _client(console) as client:
        before = (await client.get("/api/attempts")).json()
        response = await client.post(
            "/api/clips",
            json={
                "brief": {"prompt": "A product demo.", "duration_s": 6},
                "confirmed_usd": "0.01",
            },
        )
        assert response.status_code == 409
        history = await client.get("/api/attempts")
        assert history.json() == before


async def test_crashed_run_is_marked_unknown(
    sessions: SessionFactory, tmp_path: Path, png: bytes
) -> None:
    console = _console(sessions, tmp_path, CrashingNano(png))
    async with _client(console) as client:
        brief = {"prompt": "A presenter."}
        estimate = (await client.post("/api/keyframes/estimate", json=brief)).json()
        started = await client.post(
            "/api/keyframes",
            json={"brief": brief, "confirmed_usd": estimate["estimated_usd"]},
        )
        result = await _finished(client, started.json()["attempt_id"])
        assert result["status"] == "outcome_unknown"
        assert "worker disappeared" in str(result["error"])


async def test_generate_without_google(
    sessions: SessionFactory, tmp_path: Path, png: bytes
) -> None:
    console = _console(sessions, tmp_path, None, provider_available=False)
    async with _client(console) as client:
        assert (await client.get("/api/options")).status_code == 200
        before = await client.get("/api/attempts")
        assert before.status_code == 200
        estimate = await client.post("/api/keyframes/estimate", json={"prompt": "A product."})
        assert estimate.status_code == 200
        generated = await client.post(
            "/api/keyframes",
            json={
                "brief": {"prompt": "A product."},
                "confirmed_usd": estimate.json()["estimated_usd"],
            },
        )
        assert generated.status_code == 503
        assert (await client.get("/api/attempts")).json() == before.json()


async def test_media_rejects_escaping_keys(
    sessions: SessionFactory, tmp_path: Path, png: bytes
) -> None:
    console = _console(sessions, tmp_path, FakeNano(png))
    async with _client(console) as client:
        response = await client.get("/api/media/%2E%2E%2Foutside.png")
        assert response.status_code == 400


async def test_engine_graph_is_served_from_the_manifests(
    sessions: SessionFactory, tmp_path: Path
) -> None:
    console = _console(sessions, tmp_path, None, provider_available=False)
    async with _client(console) as client:
        response = await client.get("/api/engine/graph")
    assert response.status_code == 200
    graph = response.json()
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["make.image"]["cost"] == "paid"
    assert nodes["make.image"]["area"] == "feature"
    assert nodes["decide.environment.light_and_time"]["status"] == "working"
    assert nodes["decide.offer"]["status"] == "planned"
    assert nodes["decide.style.tools.from_image"]["kind"] == "tool"
    assert nodes["decide.style.tools.from_image"]["parent"] == "decide.style"
    assert nodes["middleware.ledger"]["area"] == "middleware"
    assert nodes["platform.catalog"]["status"] == "working"
    assert graph["layers"][0] == "studio"
    assert graph["middleware"][0] == "middleware.scope"
    assert sum(graph["counts"].values()) == sum(
        1 for node in graph["nodes"] if node["kind"] not in ("layer", "group")
    )


async def test_plan_mode_runs_keyframe_to_clip_for_nothing_without_a_provider(
    sessions: SessionFactory, tmp_path: Path
) -> None:
    """No credentials, no provider call, $0: exact requests and prices are recorded."""
    console = _console(sessions, tmp_path, None, provider_available=False)
    async with _client(console) as client:
        refused = await client.post(
            "/api/keyframes", json={"brief": {"prompt": "x"}, "confirmed_usd": "0"}
        )
        assert refused.status_code == 503  # produce mode needs a provider

        brief = {"prompt": "A presenter holding the product."}
        started = await client.post(
            "/api/keyframes", json={"brief": brief, "confirmed_usd": "0", "mode": "plan"}
        )
        assert started.status_code == 202
        keyframe = await _finished(client, started.json()["attempt_id"])
        assert keyframe["status"] == "succeeded"
        assert keyframe["simulated"] is True
        assert keyframe["actual_usd"] == "0.000000"
        assert keyframe["estimated_usd"] != "0.000000"
        assert str(keyframe["output_key"]).endswith(".simulated.png")

        clip_brief = {
            "prompt": "She opens the box.",
            "duration_s": 6,
            "first_frame": keyframe["output_key"],
        }
        estimate = (await client.post("/api/clips/estimate", json=clip_brief)).json()
        started = await client.post(
            "/api/clips", json={"brief": clip_brief, "confirmed_usd": "0", "mode": "plan"}
        )
        clip = await _finished(client, started.json()["attempt_id"])
        assert clip["simulated"] is True
        assert clip["status"] == "succeeded"
        assert clip["actual_usd"] == "0.000000"
        assert clip["estimated_usd"] == estimate["estimated_usd"]
        assert clip["request"] == estimate["request"]
        request = cast(dict[str, list[dict[str, str]]], clip["request"])
        assert request["images"][0]["role"] == "first_frame"
        assert clip["provider_job_id"] is None
