"""Make > Composition: the rendered scenes cut into one finished file of the ad.

Local and free, and run for real in plan mode too: cutting simulated scenes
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
from adrenaline.platform.assets.capability import LocalMediaStore


class CompositionStep(ProcessStep[CutBrief, Cut]):
    version = "make.composition/1"

    def __init__(self, media: LocalMediaStore) -> None:
        self._media = media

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
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cut.mp4"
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
        )


def _starts(brief: CutBrief) -> list[float]:
    starts: list[float] = []
    at = 0.0
    for scene in brief.scenes:
        starts.append(at)
        at += scene.seconds
    return starts


def build(kernel: Kernel) -> CompositionStep:
    return CompositionStep(kernel.get("platform.assets", LocalMediaStore))
