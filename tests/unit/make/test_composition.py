import asyncio
from pathlib import Path

import pytest

from adrenaline.make.composition.render import captions, frame_size, render_cut
from adrenaline.make.composition.schemas import CutBrief, CutScene
from adrenaline.make.image.placeholder import placeholder_png
from adrenaline.plan.handoff import EndCardPlan
from adrenaline.platform.generation.capability import MediaKind, Rendered
from adrenaline.platform.media.capability import placeholder_clip, probe


@pytest.mark.parametrize(
    ("ratio", "resolution", "size"),
    [
        ("9:16", "1080p", (1080, 1920)),
        ("4:5", "1080p", (1080, 1350)),
        ("16:9", "720p", (1280, 720)),
    ],
)
def test_the_short_side_is_the_resolution(
    ratio: str, resolution: str, size: tuple[int, int]
) -> None:
    assert frame_size(ratio, resolution) == size


def media(kind: MediaKind, key: str) -> Rendered:
    return Rendered(key=key, kind=kind, width=180, height=320, has_audio=kind is MediaKind.VIDEO)


def brief(**changes: object) -> CutBrief:
    data: dict[str, object] = {
        "variant": "a",
        "aspect_ratio": "9:16",
        "resolution": "720p",
        "scenes": (
            CutScene(
                scene="hook",
                media=media(MediaKind.VIDEO, "clip.mp4"),
                seconds=2.5,
                on_screen_text="Smoothies {in} 10 s?",
                spoken="Late again?",
            ),
            CutScene(
                scene="demo",
                media=media(MediaKind.IMAGE, "still.png"),
                seconds=2,
                motion="push_in",
                spoken="One button.",
            ),
        ),
        "end_card": EndCardPlan(seconds=1.5, text="Blend anywhere.", colour="#2bb59a"),
    }
    data.update(changes)
    return CutBrief.model_validate(data)


def test_captions_time_each_scene_and_the_end_card() -> None:
    text = captions(brief(), 720, 1280)
    events = [line for line in text.splitlines() if line.startswith("Dialogue:")]
    assert events == [
        "Dialogue: 0,0:00:00.00,0:00:02.50,Title,,0,0,0,,Smoothies (in) 10 s?",
        "Dialogue: 0,0:00:00.00,0:00:02.50,Caption,,0,0,0,,Late again?",
        "Dialogue: 0,0:00:02.50,0:00:04.50,Caption,,0,0,0,,One button.",
        "Dialogue: 0,0:00:04.50,0:00:06.00,Card,,0,0,0,,Blend anywhere.",
    ]


def test_without_captions_only_the_on_screen_text_is_shown() -> None:
    text = captions(brief(captions=False), 720, 1280)
    assert "Caption,," not in text
    assert "Title,," in text


async def test_a_cut_is_one_file_of_the_planned_length_and_frame(tmp_path: Path) -> None:
    clip, *_ = await placeholder_clip("9:16", 3)
    (tmp_path / "clip.mp4").write_bytes(clip)
    (tmp_path / "still.png").write_bytes(placeholder_png("9:16")[0])
    out = tmp_path / "out" / "cut.mp4"
    out.parent.mkdir()

    seconds = await render_cut(brief(), [tmp_path / "clip.mp4", tmp_path / "still.png"], None, out)

    measured = await probe(out)
    assert seconds == 6.0
    assert abs(measured.duration_s - 6.0) < 0.1
    assert (measured.width, measured.height) == (720, 1280)
    assert measured.has_audio


async def test_effects_are_laid_in_and_credited(tmp_path: Path) -> None:
    clip, *_ = await placeholder_clip("9:16", 3)
    (tmp_path / "clip.mp4").write_bytes(clip)
    (tmp_path / "still.png").write_bytes(placeholder_png("9:16")[0])
    process = await asyncio.create_subprocess_exec(
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
        str(tmp_path / "fx.wav"),
    )  # fmt: skip
    await process.wait()
    out = tmp_path / "out" / "cut.mp4"
    out.parent.mkdir()

    seconds = await render_cut(
        brief(), [tmp_path / "clip.mp4", tmp_path / "still.png"], None, out,
        [(0.0, 2.5, tmp_path / "fx.wav"), (2.5, 2.0, tmp_path / "fx.wav")],
    )  # fmt: skip

    measured = await probe(out)
    assert seconds == 6.0
    assert measured.has_audio
