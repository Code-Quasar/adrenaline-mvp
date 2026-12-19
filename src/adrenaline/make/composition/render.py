"""The cut, rendered with ffmpeg: scenes trimmed and framed, captions, music, end card.

Each scene becomes one segment at the cut's exact size, frame rate and audio
format, so the segments join without gaps:

    clip        trimmed to its planned length (its last frame held if short),
                cropped to fill the frame, its own audio kept
    still       moved as its shot says (push in, pull out, pan), silent
    end card    the brand colour, the logo if there is one, and its text

The segments are then joined, captions burned in from one subtitle file, and
sound effects laid in from the start of their scene with the voices, and the
music ducked under both before the whole mix is normalised to the loudness
platforms play ads at.
"""

import asyncio
import shutil
from pathlib import Path

from adrenaline.make.composition.schemas import CutBrief, CutScene
from adrenaline.plan.handoff import EndCardPlan
from adrenaline.platform.generation.capability import MediaKind

FPS = 30
SAMPLE_RATE = 48000
# Short-form platforms normalise to about -14 LUFS; louder is turned down, quieter sounds weak.
LOUDNESS_LUFS = -14
MUSIC_GAIN_DB = -14
MUSIC_FADE_S = 1.5
EFFECT_GAIN_DB = -4
EFFECT_FADE_S = 0.3
# How far a still moves over its scene, as a fraction of the frame.
STILL_MOVE = 0.12
CAPTION_FONT = "DejaVu Sans"
END_CARD_COLOUR = "#111111"

SHORT_SIDE = {"720p": 720, "1080p": 1080, "4k": 2160}


class RenderError(RuntimeError):
    """ffmpeg could not make the cut."""


def frame_size(aspect_ratio: str, resolution: str) -> tuple[int, int]:
    """Width and height, even, with the short side at the resolution."""
    width_part, _, height_part = aspect_ratio.partition(":")
    w, h = int(width_part), int(height_part)
    short = SHORT_SIDE[resolution]
    width, height = (short, round(short * h / w)) if w <= h else (round(short * w / h), short)
    return width - width % 2, height - height % 2


async def render_cut(
    brief: CutBrief,
    paths: list[Path],
    logo: Path | None,
    out: Path,
    effects: list[tuple[float, float, Path]] | None = None,
) -> float:
    """Render the cut to `out`; returns its length in seconds.

    `effects` are sound effects as (start, longest it may play, file), in seconds;
    each is trimmed to its length and faded out, so it never runs into the next scene.
    """
    width, height = frame_size(brief.aspect_ratio, brief.resolution)
    work = out.parent
    segments: list[Path] = []
    for index, (scene, path) in enumerate(zip(brief.scenes, paths, strict=True)):
        segment = work / f"segment-{index:02d}.mp4"
        await _ffmpeg(_scene_args(scene, path, width, height, segment))
        segments.append(segment)
    total = sum(scene.seconds for scene in brief.scenes)
    card = brief.end_card
    if card is not None:
        segment = work / "segment-end.mp4"
        await _ffmpeg(_end_card_args(card, logo, width, height, segment))
        segments.append(segment)
        total += card.seconds
    subtitles = work / "captions.ass"
    subtitles.write_text(captions(brief, width, height), encoding="utf-8")
    await _ffmpeg(_final_args(segments, subtitles, brief.music, effects or [], total, out))
    return total


def _scene_args(scene: CutScene, path: Path, width: int, height: int, out: Path) -> list[str]:
    seconds = f"{scene.seconds:.3f}"
    fill = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )
    silence = ["-f", "lavfi", "-t", seconds, "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo"]
    if scene.media.kind is MediaKind.VIDEO:
        video = f"{fill},fps={FPS},tpad=stop_mode=clone:stop_duration={seconds},format=yuv420p"
        audio_input = "0:a" if scene.media.has_audio else "1:a"
        return [
            "-i", str(path), *silence,
            "-filter_complex",
            f"[0:v]{video}[v];[{audio_input}]aresample={SAMPLE_RATE},apad[a]",
            "-map", "[v]", "-map", "[a]", "-t", seconds, *_encode(), str(out),
        ]  # fmt: skip
    frames = max(round(scene.seconds * FPS), 1)
    big_w, big_h = width * 2, height * 2  # move on a larger frame, so the motion is smooth
    zoom, x, y = _still_motion(scene.motion, frames)
    video = (
        f"scale={big_w}:{big_h}:force_original_aspect_ratio=increase,crop={big_w}:{big_h},"
        f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={FPS},"
        "setsar=1,format=yuv420p"
    )
    return [
        "-loop", "1", "-framerate", str(FPS), "-t", seconds, "-i", str(path), *silence,
        "-filter_complex", f"[0:v]{video}[v]",
        "-map", "[v]", "-map", "1:a", "-t", seconds, *_encode(), str(out),
    ]  # fmt: skip


def _still_motion(motion: str, frames: int) -> tuple[str, str, str]:
    """zoompan's zoom, x and y over the scene's frames."""
    move = STILL_MOVE
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    progress = f"on/{max(frames - 1, 1)}"
    if motion == "pull_out":
        return f"{1 + move}-{move}*{progress}", centre_x, centre_y
    if motion == "pan":
        return f"{1 + move}", f"(iw-iw/zoom)*{progress}", centre_y
    if motion == "static":
        return "1", "0", "0"
    return f"1+{move}*{progress}", centre_x, centre_y  # push in, and anything else, moves in


def _end_card_args(
    card: EndCardPlan, logo: Path | None, width: int, height: int, out: Path
) -> list[str]:
    seconds = f"{card.seconds:.3f}"
    colour = (card.colour or END_CARD_COLOUR).replace("#", "0x")
    inputs = [
        "-f", "lavfi", "-i", f"color=c={colour}:s={width}x{height}:d={seconds}:r={FPS}",
        "-f", "lavfi", "-t", seconds, "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo",
    ]  # fmt: skip
    video = "[0:v]format=yuv420p[v]"
    if logo is not None:
        inputs += ["-i", str(logo)]
        logo_w = width * 2 // 5
        video = (
            f"[2:v]scale={logo_w}:-1[logo];"
            f"[0:v][logo]overlay=(W-w)/2:(H-h)/2-H/10,format=yuv420p[v]"
        )
    return [
        *inputs, "-filter_complex", video,
        "-map", "[v]", "-map", "1:a", "-t", seconds, *_encode(), str(out),
    ]  # fmt: skip


def _final_args(
    segments: list[Path],
    subtitles: Path,
    music: Path | None,
    effects: list[tuple[float, float, Path]],
    total: float,
    out: Path,
) -> list[str]:
    inputs: list[str] = []
    for segment in segments:
        inputs += ["-i", str(segment)]
    joined = "".join(f"[{i}:v][{i}:a]" for i in range(len(segments)))
    graph = [
        f"{joined}concat=n={len(segments)}:v=1:a=1[joined_v][scenes_a]",
        f"[joined_v]subtitles=filename='{_filter_path(subtitles)}'[v]",
    ]
    if effects:
        first = len(segments)
        labels = ""
        for offset, (start, length, path) in enumerate(effects):
            inputs += ["-i", str(path)]
            delay = round(start * 1000)
            fade = max(length - EFFECT_FADE_S, 0)
            graph.append(
                f"[{first + offset}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
                f"atrim=0:{length:.3f},afade=t=out:st={fade:.3f}:d={EFFECT_FADE_S},"
                f"volume={EFFECT_GAIN_DB}dB,adelay={delay}:all=1[fx{offset}]"
            )
            labels += f"[fx{offset}]"
        graph.append(
            f"[scenes_a]{labels}amix=inputs={len(effects) + 1}:duration=first:normalize=0[voice]"
        )
    else:
        graph.append("[scenes_a]anull[voice]")
    loudness = f"loudnorm=I={LOUDNESS_LUFS}:TP=-1.5:LRA=11"
    if music is None:
        graph.append(f"[voice]{loudness}[a]")
    else:
        m = len(inputs) // 2  # every input so far is one "-i <path>" pair
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        fade_start = max(total - MUSIC_FADE_S, 0)
        graph += [
            f"[{m}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"atrim=0:{total:.3f},volume={MUSIC_GAIN_DB}dB,"
            f"afade=t=out:st={fade_start:.3f}:d={MUSIC_FADE_S}[music]",
            "[voice]asplit=2[voice_mix][voice_key]",
            "[music][voice_key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300"
            "[ducked]",
            f"[voice_mix][ducked]amix=inputs=2:duration=first:normalize=0,{loudness}[a]",
        ]
    return [
        *inputs, "-filter_complex", ";".join(graph),
        "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", *_encode(),
        "-movflags", "+faststart", str(out),
    ]  # fmt: skip


def captions(brief: CutBrief, width: int, height: int) -> str:
    """The subtitle file: on-screen text high, the spoken words low, the end card's text."""
    size = height // 22
    events: list[str] = []
    start = 0.0
    for scene in brief.scenes:
        end = start + scene.seconds
        if scene.on_screen_text:
            events.append(_event(start, end, "Title", scene.on_screen_text))
        if brief.captions and scene.spoken:
            events.append(_event(start, end, "Caption", scene.spoken))
        start = end
    card = brief.end_card
    if card is not None and card.text:
        events.append(_event(start, start + card.seconds, "Card", card.text))
    margin = width // 12
    style = (
        f"{CAPTION_FONT},{{size}},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,{{border}},{{outline}},0,{{align}},{margin},{margin},{{margin_v}},1"
    )
    styles = [
        ("Title", size * 13 // 10, 1, 4, 0, 8, height // 8),
        ("Caption", size, 1, 3, 0, 2, height // 7),
        ("Card", size * 12 // 10, 1, 0, 0, 2, height // 4),
    ]
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    ]
    for name, font_size, border, outline, _, align, margin_v in styles:
        lines.append(
            f"Style: {name},"
            + style.format(
                size=font_size, border=border, outline=outline, align=align, margin_v=margin_v
            )
        )
    lines += [
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *events,
    ]
    return "\n".join(lines) + "\n"


def _event(start: float, end: float, style: str, text: str) -> str:
    clean = text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", "\\N")
    return f"Dialogue: 0,{_time(start)},{_time(end)},{style},,0,0,0,,{clean.strip()}"


def _time(seconds: float) -> str:
    centis = round(seconds * 100)
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, cs = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _filter_path(path: Path) -> str:
    """A path inside a filter graph, where ':' and quotes are special."""
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _encode() -> list[str]:
    return [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-ar", str(SAMPLE_RATE), "-ac", "2",
    ]  # fmt: skip


async def _ffmpeg(args: list[str]) -> None:
    executable = shutil.which("ffmpeg")
    if executable is None:
        raise RenderError("ffmpeg is not installed")
    process = await asyncio.create_subprocess_exec(
        executable, "-v", "error", "-y", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    _, stderr = await process.communicate()
    if process.returncode != 0:
        raise RenderError(stderr.decode(errors="replace").strip()[-2000:])
