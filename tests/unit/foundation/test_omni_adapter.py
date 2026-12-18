"""The Omni adapter against a local stub of the Interactions API. No real calls."""

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from pydantic import SecretStr

from adrenaline.foundation.errors import OutcomeUnknownError
from adrenaline.foundation.google.omni import (
    ImageInput,
    JobState,
    OmniAdapter,
    OmniRequest,
    file_name,
)
from adrenaline.foundation.google.provider import GoogleProvider

VIDEO_URI = "https://generativelanguage.googleapis.com/v1beta/files/abc123:download?alt=media"


def interaction(status: str, *, video: bool = False) -> dict[str, Any]:
    body: dict[str, Any] = {"id": "v1_job", "status": status, "model": "gemini-omni-1.2-flash"}
    if video:
        body["steps"] = [
            {
                "type": "model_output",
                "content": [{"type": "video", "uri": VIDEO_URI, "mime_type": "video/mp4"}],
            }
        ]
        body["usage"] = {
            "total_input_tokens": 40,
            "total_output_tokens": 34752,
            "output_tokens_by_modality": [{"modality": "video", "tokens": 34752}],
        }
    return body


@dataclass
class Api:
    create_status: int = 200
    create_body: dict[str, Any] = field(default_factory=lambda: interaction("in_progress"))
    get_bodies: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    received: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    creates: int = 0


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[Api]:
    state = Api()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            state.creates += 1
            length = int(self.headers["Content-Length"])
            state.received.append(json.loads(self.rfile.read(length)))
            self.reply(state.create_status, state.create_body)

        def do_GET(self) -> None:
            self.reply(200, state.get_bodies.pop(0))

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield state
    server.shutdown()
    server.server_close()


def adapter() -> OmniAdapter:
    return OmniAdapter(GoogleProvider(SecretStr("test-key-not-real"), timeout_ms=5_000))


REQUEST = OmniRequest(
    compiler_version="test",
    api_model="gemini-omni-1.2-flash",
    images=(ImageInput(role="reference", path="/x/p.png", mime_type="image/png", sha256="h1"),),
    text="A blender on a desk. Use the other images as references.",
    aspect_ratio="9:16",
    duration_s=6,
    resolution="720p",
)


async def test_submit_sends_the_compiled_request(api: Api) -> None:
    snapshot = await adapter().submit(
        REQUEST, {"h1": "https://files/ref"}, background=True, timeout_s=10
    )
    assert snapshot.job_id == "v1_job"
    assert snapshot.state is JobState.RUNNING
    sent = api.received[0]
    assert sent["model"] == "gemini-omni-1.2-flash"
    assert sent["background"] is True
    assert sent["store"] is True
    assert sent["response_format"] == {
        "type": "video",
        "delivery": "uri",
        "aspect_ratio": "9:16",
        "duration": "6s",
        "resolution": "720p",
    }
    # The SDK wraps the parts in one user turn; order binds image roles.
    (turn,) = sent["input"]
    assert turn["type"] == "user_input"
    assert [part["type"] for part in turn["content"]] == ["image", "text"]
    assert turn["content"][0]["uri"] == "https://files/ref"


async def test_ambiguous_submit_is_not_resent(api: Api) -> None:
    api.create_status = 500
    api.create_body = {"error": {"code": 500, "message": "stubbed"}}
    with pytest.raises(OutcomeUnknownError):
        await adapter().submit(REQUEST, {"h1": "u"}, background=True, timeout_s=10)
    assert api.creates == 1


async def test_poll_reads_video_and_usage(api: Api) -> None:
    api.get_bodies = [interaction("completed", video=True)]
    snapshot = await adapter().poll("v1_job")
    assert snapshot.state is JobState.SUCCEEDED
    assert snapshot.video_uri == VIDEO_URI
    assert snapshot.usage is not None
    assert snapshot.usage.output_tokens_by_modality == {"video": 34752}
    assert snapshot.usage.total_output_tokens == 34752


@pytest.mark.parametrize(
    ("status", "state"),
    [
        ("queued", JobState.RUNNING),
        ("in_progress", JobState.RUNNING),
        ("failed", JobState.FAILED),
        ("incomplete", JobState.FAILED),
        ("cancelled", JobState.CANCELLED),
    ],
)
async def test_provider_statuses_map_to_job_states(api: Api, status: str, state: JobState) -> None:
    api.get_bodies = [interaction(status)]
    assert (await adapter().poll("v1_job")).state is state


@pytest.mark.parametrize(
    "uri",
    [
        VIDEO_URI,
        "https://generativelanguage.googleapis.com/v1beta/files/abc123",
        "http://127.0.0.1:9/v1beta/files/abc123:download?alt=media",
        "files/abc123",
    ],
)
def test_file_name_from_any_uri_form(uri: str) -> None:
    assert file_name(uri) == "files/abc123"
