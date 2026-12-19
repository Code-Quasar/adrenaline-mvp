"""Make > Composition: rendered scenes and audio in, a finished cut out."""

from enum import StrEnum

from pydantic import Field

from adrenaline.decide.output.schemas import AspectRatio
from adrenaline.kernel.contract import FrozenSchema, MediaKey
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


class Cut(FrozenSchema):
    """One finished file of the ad, in one aspect ratio."""

    key: MediaKey
    aspect_ratio: AspectRatio
    duration_s: float = Field(gt=0)
    scenes: tuple[str, ...] = Field(min_length=1, description="Scene ids, in order.")
    audio: tuple[AudioTrack, ...] = ()
    captions_burned: bool = False
    simulated: bool = False
