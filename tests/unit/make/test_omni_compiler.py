from pathlib import Path

import pytest

from adrenaline.make.video.compiler import (
    COMPILER_VERSION,
    BriefRejectedError,
    ClipBrief,
    compile_clip,
)
from adrenaline.platform.catalog.capability import ModelCatalog, ModelSpec


@pytest.fixture(scope="module")
def omni() -> ModelSpec:
    return ModelCatalog.load().get("google/gemini-omni-1.2-flash")


def png(path: Path, content: bytes = b"\x89PNG fake") -> Path:
    path.write_bytes(content)
    return path


def test_text_only_clip(omni: ModelSpec) -> None:
    request = compile_clip(ClipBrief(prompt="  A blender on a desk.  ", duration_s=6), omni)
    assert request.compiler_version == COMPILER_VERSION
    assert request.api_model == "gemini-omni-1.2-flash"
    assert request.text == "A blender on a desk."
    assert request.response_format("gs://b/out/") == {
        "type": "video",
        "delivery": "uri",
        "gcs_uri": "gs://b/out/",
        "aspect_ratio": "9:16",
        "duration": "6s",
        "resolution": "720p",
    }


def test_images_are_ordered_and_roles_stated(omni: ModelSpec, tmp_path: Path) -> None:
    brief = ClipBrief(
        prompt="She picks up the blender and smiles.",
        duration_s=8,
        first_frame=png(tmp_path / "start.png", b"start"),
        references=(png(tmp_path / "product.png", b"product"),),
    )
    request = compile_clip(brief, omni)
    assert [i.role for i in request.images] == ["first_frame", "reference"]
    assert "Use the first image as the starting frame." in request.text
    assert "references for people and objects" in request.text


def test_fingerprint_ignores_file_location(omni: ModelSpec, tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    first = compile_clip(ClipBrief(prompt="x", duration_s=5, references=(png(a / "p.png"),)), omni)
    moved = compile_clip(ClipBrief(prompt="x", duration_s=5, references=(png(b / "p.png"),)), omni)
    longer = compile_clip(ClipBrief(prompt="x", duration_s=6, references=(png(a / "p.png"),)), omni)
    assert first.fingerprint() == moved.fingerprint()
    assert first.fingerprint() != longer.fingerprint()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"duration_s": 16}, "duration"),
        ({"aspect_ratio": "1:1"}, "aspect ratio"),
        ({"resolution": "8k"}, "resolution"),
    ],
)
def test_limits_are_enforced(omni: ModelSpec, change: dict[str, object], message: str) -> None:
    brief = ClipBrief.model_validate({"prompt": "x", "duration_s": 6, **change})
    with pytest.raises(BriefRejectedError, match=message):
        compile_clip(brief, omni)


def test_too_many_images(omni: ModelSpec, tmp_path: Path) -> None:
    images = tuple(png(tmp_path / f"{i}.png") for i in range(7))
    with pytest.raises(BriefRejectedError, match="at most 6"):
        compile_clip(ClipBrief(prompt="x", duration_s=6, references=images), omni)


def test_unsupported_image_type(omni: ModelSpec, tmp_path: Path) -> None:
    gif = tmp_path / "x.gif"
    gif.write_bytes(b"GIF")
    with pytest.raises(BriefRejectedError, match="PNG"):
        compile_clip(ClipBrief(prompt="x", duration_s=6, references=(gif,)), omni)
