"""Make > Composition: the rendered scenes cut into one finished file of the ad.

The editor's cut is drawn by the Remotion editor (editor/) when it is
installed; otherwise, and for a cut with no edit, by ffmpeg. Either way it is
local and free, and run for real in plan mode too: cutting simulated scenes
shows the ad's rhythm, captions and music before any of it is paid for. The
file is labelled simulated when any scene in it was.
"""

import tempfile
from pathlib import Path
from uuid import uuid4

from adrenaline.kernel.chain import Call
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import ProcessStep
from adrenaline.make.composition.render import render_cut
from adrenaline.make.composition.schemas import AudioTrack, Cut, CutBrief, TrackKind
from adrenaline.make.composition.timeline import editor_ready, place, render_timeline
from adrenaline.platform.assets.capability import LocalMediaStore


class CompositionStep(ProcessStep[CutBrief, Cut]):
    version = "make.composition/2"

    def __init__(self, media: LocalMediaStore, editor: Path | None = None) -> None:
        self._media = media
        # The Remotion editor, when installed: it draws the editor's cut.
        editor = editor.resolve() if editor is not None else None
        self._editor = editor if editor is not None and editor_ready(editor) else None

    async def process(self, brief: CutBrief, call: Call) -> Cut:
        paths = [self._media.path(scene.media.key) for scene in brief.scenes]
        starts = _starts(brief)
        effects = [
            (start, scene.seconds, self._media.path(key))
            for scene, start in zip(brief.scenes, starts, strict=True)
            for key in scene.effects
        ]
        card = brief.end_card
        logo = self._media.path(card.logo) if card is not None and card.logo else None
        simulated = any(scene.media.simulated for scene in brief.scenes)
        ratio = brief.aspect_ratio.replace(":", "x")
        label = ".simulated" if simulated else ""
        key = (
            f"{call.actor.workspace_id}/cuts/{brief.variant}-{ratio}-{uuid4().hex[:12]}{label}.mp4"
        )
        renderer = "remotion" if self._editor is not None and brief.edit is not None else "ffmpeg"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cut.mp4"
            if self._editor is not None and brief.edit is not None:
                placed = place(
                    brief,
                    brief.edit,
                    {scene.scene: path for scene, path in zip(brief.scenes, paths, strict=True)},
                    {
                        scene.scene: [self._media.path(key) for key in scene.effects]
                        for scene in brief.scenes
                    },
                    logo,
                )
                seconds = await render_timeline(placed, self._editor, Path(tmp), out)
            else:
                seconds = await render_cut(brief, paths, logo, out, effects)
            await self._media.put_file(key, out)
        audio: list[AudioTrack] = []
        if brief.music is not None:
            name = brief.music_title or brief.music.name
            audio.append(AudioTrack(kind=TrackKind.MUSIC, key=f"music-library/{name}"))
        credits = dict(brief.credits)
        for scene, start in zip(brief.scenes, starts, strict=True):
            audio += [
                AudioTrack(kind=TrackKind.SFX, key=key, start_s=start, credit=credits.get(key))
                for key in scene.effects
            ]
        return Cut(
            key=key,
            aspect_ratio=brief.aspect_ratio,
            duration_s=seconds,
            scenes=tuple(scene.scene for scene in brief.scenes),
            audio=tuple(audio),
            captions_burned=brief.captions,
            simulated=simulated,
            renderer=renderer,
        )


def _starts(brief: CutBrief) -> list[float]:
    starts: list[float] = []
    at = 0.0
    for scene in brief.scenes:
        starts.append(at)
        at += scene.seconds
    return starts


def build(kernel: Kernel) -> CompositionStep:
    return CompositionStep(
        kernel.get("platform.assets", LocalMediaStore), editor=kernel.settings.editor_root
    )
