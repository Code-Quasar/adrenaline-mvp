"""Objective facts about a media file, from ffprobe, and checks against expectations.

Only measurable properties are checked here. Whether a clip is good is a
human or advisory judgement and never triggers regeneration by itself.
"""

import asyncio
import json
import shutil
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

# Generated clips may differ from the requested length by a few frames.
DURATION_TOLERANCE_S = 0.5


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
class ClipExpectation:
    duration_s: float
    aspect_ratio: str  # "9:16"
    audio: bool


async def probe(path: Path) -> MediaProbe:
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
    return parse_probe(json.loads(stdout))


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


def check_clip(probe: MediaProbe, expected: ClipExpectation) -> list[str]:
    """Measurable problems; an empty list means the clip meets the request."""
    issues: list[str] = []
    if abs(probe.duration_s - expected.duration_s) > DURATION_TOLERANCE_S:
        issues.append(f"duration {probe.duration_s:.2f}s, expected {expected.duration_s:g}s")
    want_w, _, want_h = expected.aspect_ratio.partition(":")
    if probe.width * int(want_h) != probe.height * int(want_w):
        issues.append(f"frame {probe.width}x{probe.height} is not {expected.aspect_ratio}")
    if expected.audio and not probe.has_audio:
        issues.append("no audio stream")
    return issues
