from pathlib import Path

import pytest

from adrenaline.foundation.catalog import ModelCatalog, ModelSpec
from adrenaline.generation.inputs import BriefRejectedError
from adrenaline.generation.nano_banana.compiler import (
    COMPILER_VERSION,
    KeyframeBrief,
    compile_keyframe,
)


@pytest.fixture(scope="module")
def nano() -> ModelSpec:
    return ModelCatalog.load().get("google/gemini-nano-banana-2.1")


def test_keyframe_request(nano: ModelSpec, tmp_path: Path) -> None:
    product = tmp_path / "blender.jpg"
    product.write_bytes(b"jpg")
    request = compile_keyframe(
        KeyframeBrief(prompt="A student holding the blender.", references=(product,)), nano
    )
    assert request.compiler_version == COMPILER_VERSION
    assert request.response_format()["aspect_ratio"] == "9:16"
    assert request.response_format()["image_size"] == "2K"
    assert request.images[0].mime_type == "image/jpeg"
    assert "references for the people and products" in request.text


@pytest.mark.parametrize(
    ("change", "message"),
    [({"aspect_ratio": "7:3"}, "aspect ratio"), ({"image_size": "8K"}, "size")],
)
def test_limits(nano: ModelSpec, change: dict[str, str], message: str) -> None:
    with pytest.raises(BriefRejectedError, match=message):
        compile_keyframe(KeyframeBrief.model_validate({"prompt": "x", **change}), nano)


def test_compilers_refuse_the_wrong_model(nano: ModelSpec) -> None:
    omni = ModelCatalog.load().get("google/gemini-omni-1.2-flash")
    with pytest.raises(BriefRejectedError, match="does not generate images"):
        compile_keyframe(KeyframeBrief(prompt="x"), omni)
