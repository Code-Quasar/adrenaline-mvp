"""Real media files for tests, made with ffmpeg."""

import shutil
import subprocess
from pathlib import Path


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def make_clip(path: Path, *, seconds: float, width: int, height: int, audio: bool = True) -> Path:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i"]
    command += [f"testsrc=duration={seconds}:size={width}x{height}:rate=24"]
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    command += ["-c:a", "aac"] if audio else []
    command += ["-shortest", str(path)]
    subprocess.run(command, check=True, capture_output=True)
    return path


def make_image(path: Path, *, width: int, height: int) -> Path:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i"]
    command += [f"testsrc=size={width}x{height}", "-frames:v", "1", str(path)]
    subprocess.run(command, check=True, capture_output=True)
    return path
