"""Engine Console API safety rules and a complete fake generation."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from adrenaline.api.app import create_app
from adrenaline.api.console import Console
from adrenaline.assets.store import LocalMediaStore
from adrenaline.core.settings import Settings
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.google.interactions import JobUsage
from adrenaline.foundation.google.nano_banana import ImageRequest, ImageResult
from adrenaline.foundation.google.omni import JobSnapshot, OmniRequest
from adrenaline.foundation.pricing import PricingCatalog
from adrenaline.production.clips import ClipService
from adrenaline.production.keyframes import KeyframeService
from adrenaline.tenancy.service import TenancyService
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
    pricing = PricingCatalog.load(models)
    media = LocalMediaStore(root)
    keyframes = (
        KeyframeService(sessions, models, pricing, nano, media)
        if provider_available and nano is not None
        else None
    )
    clips = (
        ClipService(sessions, models, pricing, UnusedOmni(), media) if provider_available else None
    )
    return Console(
        settings=_settings(root),
        sessions=sessions,
        models=models,
        pricing=pricing,
        media=media,
        tenancy=TenancyService(sessions),
        keyframes=keyframes,
        clips=clips,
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
