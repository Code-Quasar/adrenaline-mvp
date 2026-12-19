"""The edit as a timeline for the Remotion editor (editor/), and its render.

The editor decides the edit in seconds and scene ids; this places it: every
shot, title, caption and sound in frames, every file copied into one public
folder the renderer reads from. It mirrors editor/src/timeline.ts; change both
together. The render is local and free, like the ffmpeg cut it stands in for.
"""

import asyncio
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adrenaline.make.composition.render import (
    EFFECT_FADE_S,
    EFFECT_GAIN_DB,
    END_CARD_COLOUR,
    FPS,
    LOUDNESS_LUFS,
    MUSIC_GAIN_DB,
    RenderError,
    frame_size,
)
from adrenaline.make.composition.schemas import CutBrief
from adrenaline.make.edit.schemas import Edit, Transition
from adrenaline.platform.generation.capability import MediaKind

# Latin from Ubuntu Sans, Arabic (Tunisian Darija) from Noto Sans Arabic.
FONT = "'Ubuntu Sans', 'Noto Sans Arabic', sans-serif"
DEFAULT_ACCENT = "#ffd23f"
# The end card fades in over the last shot.
END_CARD_FADE_S = 0.3
# Words per caption line, so each is read at a glance.
CAPTION_WORDS = 4


@dataclass(frozen=True, slots=True)
class Placed:
    """A timeline and the files it names, ready to render."""

    timeline: dict[str, Any]
    files: dict[str, Path]  # name in the public folder -> file
    seconds: float


def frames(seconds: float) -> int:
    return max(round(seconds * FPS), 0)


def gain(db: float) -> float:
    return round(10 ** (db / 20), 3)


def place(
    brief: CutBrief,
    edit: Edit,
    paths: dict[str, Path],
    effects: dict[str, list[Path]],
    logo: Path | None,
) -> Placed:
    """The edit in frames. `paths` and `effects` are each scene's media and sound files."""
    width, height = frame_size(brief.aspect_ratio, brief.resolution)
    scenes = {scene.scene: scene for scene in brief.scenes}
    files: dict[str, Path] = {}
    shots: list[dict[str, Any]] = []
    starts: dict[str, int] = {}
    plays: dict[str, int] = {}
    at = 0
    for index, shot in enumerate(edit.shots):
        scene = scenes[shot.scene]
        path = paths[shot.scene]
        name = f"shot-{index:02d}{path.suffix}"
        files[name] = path
        length = max(frames(shot.seconds), 1)
        overlap = 0 if shot.transition_in is Transition.CUT else frames(shot.transition_s)
        at -= overlap
        starts[shot.scene], plays[shot.scene] = at, length
        video = scene.media.kind is MediaKind.VIDEO
        shots.append(
            {
                "src": name,
                "kind": "video" if video else "image",
                "trimStartFrames": frames(shot.trim_start_s),
                "frames": length,
                "transition": {"kind": shot.transition_in.value, "frames": overlap},
                "motion": scene.motion,
                "volume": 1.0 if video and scene.media.has_audio else 0.0,
            }
        )
        at += length
    shots_end = at

    titles = [
        {
            "text": title.text,
            "fromFrame": starts[title.scene] + frames(title.at_s),
            "frames": min(frames(title.seconds), plays[title.scene] - frames(title.at_s)),
            "animation": title.animation.value,
            "position": title.position.value,
            "emphasis": title.emphasis,
        }
        for title in edit.titles
        if title.scene in starts
    ]
    captions: list[dict[str, Any]] = []
    if brief.captions:
        for shot in edit.shots:
            spoken = scenes[shot.scene].spoken
            if spoken:
                captions += caption_lines(spoken, starts[shot.scene], plays[shot.scene])

    audio: list[dict[str, Any]] = []
    for scene_id, sounds in effects.items():
        if scene_id not in starts:
            continue
        for n, path in enumerate(sounds):
            name = f"sfx-{scene_id}-{n}{path.suffix}"
            files[name] = path
            audio.append(
                {
                    "src": name,
                    "fromFrame": starts[scene_id],
                    "frames": plays[scene_id],
                    "volume": gain(EFFECT_GAIN_DB),
                    "fadeOutFrames": frames(EFFECT_FADE_S),
                }
            )

    total = shots_end
    end_card = None
    plan = brief.end_card
    if plan is not None:
        fade = frames(END_CARD_FADE_S)
        card_frames = frames(plan.seconds) + fade
        total += card_frames - fade
        logo_name = None
        if logo is not None:
            logo_name = f"logo{logo.suffix}"
            files[logo_name] = logo
        decided = edit.end_card
        end_card = {
            "frames": card_frames,
            "headline": decided.headline if decided else plan.text,
            "button": decided.button if decided else None,
            "colour": plan.colour or END_CARD_COLOUR,
            "logo": logo_name,
        }

    music = None
    if brief.music is not None:
        files["music" + brief.music.suffix] = brief.music
        music = {
            "src": "music" + brief.music.suffix,
            "fromFrame": 0,
            "frames": total,
            "volume": gain(MUSIC_GAIN_DB),
            "fadeOutFrames": frames(1.5),
        }

    accent = edit.accent_colour or (plan.colour if plan else None) or DEFAULT_ACCENT
    timeline = {
        "fps": FPS,
        "width": width,
        "height": height,
        "durationInFrames": total,
        "font": FONT,
        "accent": accent,
        "shots": shots,
        "titles": titles,
        "captions": captions,
        "audio": audio,
        "music": music,
        "endCard": end_card,
    }
    return Placed(timeline=timeline, files=files, seconds=total / FPS)


def caption_lines(spoken: str, start: int, length: int) -> list[dict[str, Any]]:
    """The spoken line in short lines, each on screen for its share of the words."""
    lines: list[list[str]] = [[]]
    for word in spoken.split():
        if len(lines[-1]) >= CAPTION_WORDS:
            lines.append([])
        lines[-1].append(word)
        if re.search(r"[.!?,;:]$", word) and len(lines[-1]) >= 2:
            lines.append([])
    lines = [line for line in lines if line]
    count = sum(len(line) for line in lines)
    placed: list[dict[str, Any]] = []
    at = start
    for n, line in enumerate(lines):
        share = length - (at - start) if n == len(lines) - 1 else round(length * len(line) / count)
        placed.append({"text": " ".join(line), "fromFrame": at, "frames": max(share, 1)})
        at += share
    return placed


def editor_ready(editor: Path) -> bool:
    """The Remotion editor is installed and Node can run it."""
    return (editor / "node_modules" / "@remotion" / "renderer").is_dir() and bool(
        shutil.which("node")
    )


async def render_timeline(placed: Placed, editor: Path, work: Path, out: Path) -> float:
    """Render the placed timeline with Remotion, then set the loudness platforms expect."""
    public = work / "public"
    public.mkdir()
    for name, path in placed.files.items():
        shutil.copyfile(path, public / name)
    spec = work / "timeline.json"
    spec.write_text(json.dumps(placed.timeline), encoding="utf-8")
    drawn = work / "drawn.mp4"
    await _run(["node", str(editor / "render.mjs"), str(spec), str(public), str(drawn)], cwd=editor)
    loudness = [
        "ffmpeg", "-v", "error", "-y", "-i", str(drawn), "-c:v", "copy",
        "-af", f"loudnorm=I={LOUDNESS_LUFS}:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(out),
    ]  # fmt: skip
    await _run(loudness, cwd=work)
    return placed.seconds


async def _run(args: list[str], *, cwd: Path) -> None:
    process = await asyncio.create_subprocess_exec(
        *args, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        detail = (stderr or stdout).decode(errors="replace").strip()[-2000:]
        raise RenderError(f"{Path(args[1]).name if args[0] == 'node' else args[0]}: {detail}")
