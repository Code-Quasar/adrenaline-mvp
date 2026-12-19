from pathlib import Path

import pytest

from adrenaline.middleware.quality.capability import check_clip, check_image
from adrenaline.platform.media.capability import Expectation, parse_probe, probe, probe_image
from tests.media import ffmpeg_available, make_clip, make_image

needs_ffmpeg = pytest.mark.skipif(not ffmpeg_available(), reason="needs ffmpeg and ffprobe")


@needs_ffmpeg
async def test_probe_reads_a_real_clip(tmp_path: Path) -> None:
    facts = await probe(make_clip(tmp_path / "c.mp4", seconds=3, width=360, height=640))
    assert (facts.width, facts.height) == (360, 640)
    assert facts.has_audio
    assert facts.fps == 24
    assert abs(facts.duration_s - 3) < 0.2
    assert check_clip(facts, Expectation(duration_s=3, aspect_ratio="9:16", audio=True)) == []


@needs_ffmpeg
async def test_problems_are_reported_not_hidden(tmp_path: Path) -> None:
    clip = make_clip(tmp_path / "c.mp4", seconds=2, width=640, height=360, audio=False)
    issues = check_clip(
        await probe(clip), Expectation(duration_s=6, aspect_ratio="9:16", audio=True)
    )
    assert len(issues) == 3
    assert any("duration" in i for i in issues)
    assert any("9:16" in i for i in issues)
    assert "no audio stream" in issues


def test_parse_rejects_files_without_video() -> None:
    with pytest.raises(RuntimeError, match="no video"):
        parse_probe({"streams": [{"codec_type": "audio"}], "format": {"duration": "1"}})


@needs_ffmpeg
async def test_image_aspect_allows_model_rounding(tmp_path: Path) -> None:
    # Nano Banana's 9:16 at 1K is 768x1376, not exactly 9:16.
    facts = await probe_image(make_image(tmp_path / "k.png", width=768, height=1376))
    assert (facts.width, facts.height, facts.codec) == (768, 1376, "png")
    assert check_image(facts, "9:16") == []
    assert check_image(facts, "16:9") == ["image 768x1376 is not 16:9"]
