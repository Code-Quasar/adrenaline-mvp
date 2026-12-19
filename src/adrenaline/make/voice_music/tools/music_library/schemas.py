"""Make > Voice and music > Music library: what is asked of the library, and what it gives."""

from pathlib import Path

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Track(FrozenSchema):
    """One licensed track, as listed in the library's `library.yaml`."""

    file: str = Field(description="The audio file, relative to the library folder.")
    title: str
    moods: tuple[str, ...] = Field(min_length=1, description="Words like 'warm', 'upbeat'.")
    energy: str = Field(description="low, medium or high.")
    seconds: float = Field(gt=0)
    licence: str = Field(min_length=1, description="Who may use it, and how.")


class MusicQuery(FrozenSchema):
    mood: str = Field(description="The mood and energy wanted, in words.")
    seconds: float = Field(gt=0, description="How long the ad runs.")


class MusicPick(FrozenSchema):
    """The track that fits best, or none when nothing in the library fits."""

    track: Track | None = None
    path: Path | None = None
    reason: str
