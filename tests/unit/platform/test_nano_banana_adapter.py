"""Nano Banana adapter and the Cloud Storage exchange, against a local stub. No real calls."""

import base64
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from adrenaline.platform.providers.errors import OutcomeUnknownError
from adrenaline.platform.providers.google.interactions import ImageInput
from adrenaline.platform.providers.google.nano_banana import ImageRequest, NanoBananaAdapter
from tests.google_stub import GoogleStub, Reply, google_stub, stub_provider


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[GoogleStub]:
    with google_stub(monkeypatch) as stub:
        yield stub


def request(tmp_path: Path) -> ImageRequest:
    reference = tmp_path / "product.png"
    reference.write_bytes(b"product-bytes")
    return ImageRequest(
        compiler_version="test",
        api_model="gemini-nano-banana-2.1",
        images=(
            ImageInput(role="reference", path=str(reference), mime_type="image/png", sha256="h"),
        ),
        text="A presenter holding the product.",
        aspect_ratio="9:16",
        image_size="2K",
    )


@pytest.fixture
def bucket(stub: GoogleStub) -> dict[str, bytes]:
    return stub.serve_storage()


def completed(content: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": "v1_img",
        "status": "completed",
        "model": "gemini-nano-banana-2.1",
        "steps": [{"type": "model_output", "content": content}],
        "usage": {
            "total_input_tokens": 300,
            "total_output_tokens": 1780,
            "output_tokens_by_modality": [{"modality": "image", "tokens": 1680}],
        },
    }


async def test_generates_an_inline_image(
    stub: GoogleStub, bucket: dict[str, bytes], tmp_path: Path
) -> None:
    image = base64.b64encode(b"\x89PNG generated").decode()
    stub.answer(
        "POST",
        "/interactions",
        Reply(body=completed([{"type": "image", "data": image, "mime_type": "image/png"}])),
    )
    result = await NanoBananaAdapter(stub_provider()).generate(request(tmp_path), timeout_s=10)

    assert result.image == b"\x89PNG generated"
    assert result.explanation is None
    assert result.usage is not None
    assert result.usage.output_tokens_by_modality == {"image": 1680}
    (call,) = stub.requests("POST", "/interactions")
    assert call.path.startswith("/v1beta1/projects/test-project/locations/global/interactions")
    assert call.headers["Authorization"] == "Bearer test-token-not-real"
    (turn,) = call.json()["input"]
    reference, text = turn["content"]
    # The reference went to the exchange bucket once, named by its content hash.
    assert reference["uri"] == "gs://test-bucket/lab/inputs/h.png"
    assert bucket["lab/inputs/h.png"] == b"product-bytes"
    assert text["text"] == "A presenter holding the product."
    assert call.json()["response_format"]["image_size"] == "2K"


async def test_refusal_is_explained_not_hidden(
    stub: GoogleStub, bucket: dict[str, bytes], tmp_path: Path
) -> None:
    stub.answer(
        "POST",
        "/interactions",
        Reply(body=completed([{"type": "text", "text": "I can't make that image."}])),
    )
    result = await NanoBananaAdapter(stub_provider()).generate(request(tmp_path), timeout_s=10)
    assert result.image is None
    assert result.explanation == "I can't make that image."


async def test_ambiguous_generation_is_not_resent(
    stub: GoogleStub, bucket: dict[str, bytes], tmp_path: Path
) -> None:
    stub.answer("POST", "/interactions", Reply(504, {"error": {"code": 504, "message": "x"}}))
    with pytest.raises(OutcomeUnknownError):
        await NanoBananaAdapter(stub_provider()).generate(request(tmp_path), timeout_s=10)
    assert len(stub.requests("POST", "/interactions")) == 1


async def test_inputs_are_uploaded_once_and_outputs_read(
    stub: GoogleStub, bucket: dict[str, bytes], tmp_path: Path
) -> None:
    storage = stub_provider().storage
    path = tmp_path / "frame.png"
    path.write_bytes(b"frame")

    uri = await storage.put_input(path, sha256="abc", mime_type="image/png")
    again = await storage.put_input(path, sha256="abc", mime_type="image/png")
    assert uri == again == "gs://test-bucket/lab/inputs/abc.png"
    assert len(stub.requests("POST", "/upload/storage/")) == 1

    bucket["lab/outputs/ws/a/sample_0.mp4"] = b"video-bytes"
    assert await storage.read("gs://test-bucket/lab/outputs/ws/a/sample_0.mp4") == b"video-bytes"
