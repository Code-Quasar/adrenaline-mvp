"""Make > Composition: rendered scenes and audio in, a finished cut out."""

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import Field

from adrenaline.decide.output.schemas import AspectRatio
from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.make.edit.schemas import Edit
from adrenaline.plan.handoff import EndCardPlan
from adrenaline.platform.generation.capability import Rendered


class SceneMedia(FrozenSchema):
    """One scene's rendered media: which scene, and the file a media step made for it."""

    scene: str
    media: Rendered

    @property
    def simulated(self) -> bool:
        return self.media.simulated


class TrackKind(StrEnum):
    VOICEOVER = "voiceover"
    MUSIC = "music"
    SFX = "sfx"


class AudioTrack(FrozenSchema):
    kind: TrackKind
    key: MediaKey
    start_s: float = Field(default=0, ge=0)
    gain_db: float = 0
    credit: str | None = Field(default=None, description="Who made it, where from, its licence.")


class Cut(FrozenSchema):
    """One finished file of the ad, in one aspect ratio."""

    key: MediaKey
    aspect_ratio: AspectRatio
    duration_s: float = Field(gt=0)
    scenes: tuple[str, ...] = Field(min_length=1, description="Scene ids, in order.")
    audio: tuple[AudioTrack, ...] = ()
    captions_burned: bool = False
    simulated: bool = False
    renderer: str = Field(default="ffmpeg", description="What drew it: remotion or ffmpeg.")


class CutScene(FrozenSchema):
    """One scene as the edit sees it: its media, how long it plays, and its words."""

    scene: str
    media: Rendered
    seconds: float = Field(gt=0)
    motion: str = Field(default="static", description="Camera motion, for a still to move with.")
    on_screen_text: str | None = None
    spoken: str | None = Field(default=None, description="The line spoken, for the captions.")
    effects: tuple[MediaKey, ...] = Field(default=(), description="Sound effects, from its start.")


class CutBrief(FrozenSchema):
    """One finished file: the scenes in order, and how they are finished."""

    variant: str
    scenes: tuple[CutScene, ...] = Field(min_length=1)
    aspect_ratio: AspectRatio
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    captions: bool = True
    music: Path | None = Field(default=None, description="A licensed track, ducked under voices.")
    music_title: str | None = None
    end_card: EndCardPlan | None = None
    credits: tuple[tuple[MediaKey, str], ...] = Field(
        default=(), description="Each sound effect's credit, by its key."
    )
    edit: Edit | None = Field(
        default=None, description="The editor's cut; None: each scene as planned, cut hard."
    )
