"""Objective facts about a media file, from ffprobe.

`Expectation` says what a feature asked for; the quality middleware compares
the two after every output.
"""

import asyncio
import json
import shutil
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from adrenaline.core import trace


class ProbeError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class MediaProbe:
    duration_s: float
    width: int
    height: int
    fps: float | None
    video_codec: str
    has_audio: bool
    audio_codec: str | None


@dataclass(frozen=True, slots=True)
class ImageProbe:
    width: int
    height: int
    codec: str


@dataclass(frozen=True, slots=True)
class Expectation:
    """What an output should measure: set by the feature, checked by quality."""

    aspect_ratio: str  # "9:16"
    duration_s: float | None = None  # video only
    audio: bool = False


async def probe(path: Path) -> MediaProbe:
    with trace.step("media", "probe video") as out:
        facts = parse_probe(await _ffprobe(path))
        out["facts"] = facts
    return facts


async def probe_image(path: Path) -> ImageProbe:
    with trace.step("media", "probe image") as out:
        streams: list[dict[str, Any]] = (await _ffprobe(path)).get("streams", [])
        if not streams or "width" not in streams[0]:
            raise ProbeError("not an image")
        first = streams[0]
        facts = ImageProbe(
            width=int(first["width"]),
            height=int(first["height"]),
            codec=str(first.get("codec_name")),
        )
        out["facts"] = facts
    return facts


async def _ffprobe(path: Path) -> dict[str, Any]:
    executable = shutil.which("ffprobe")
    if executable is None:
        raise ProbeError("ffprobe is not installed")
    process = await asyncio.create_subprocess_exec(
        executable,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        raise ProbeError(f"ffprobe failed: {stderr.decode(errors='replace').strip()}")
    report: dict[str, Any] = json.loads(stdout)
    return report


def parse_probe(report: dict[str, Any]) -> MediaProbe:
    streams: list[dict[str, Any]] = report.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise ProbeError("no video stream")
    duration = report.get("format", {}).get("duration") or video.get("duration")
    if duration is None:
        raise ProbeError("unknown duration")
    rate = video.get("avg_frame_rate") or "0/0"
    numerator, _, denominator = rate.partition("/")
    fps = (
        float(Fraction(int(numerator), int(denominator))) if denominator not in ("", "0") else None
    )
    return MediaProbe(
        duration_s=float(duration),
        width=int(video["width"]),
        height=int(video["height"]),
        fps=fps,
        video_codec=str(video.get("codec_name", "")),
        has_audio=audio is not None,
        audio_codec=str(audio.get("codec_name")) if audio is not None else None,
    )
