"""Decide > Edit and sound: rhythm, transitions, music and sound design."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Music(FrozenSchema):
    mood: str
    energy: str
    library_track: str | None = Field(default=None, description="A track picked from the library.")


class Edit(FrozenSchema):
    pacing: str = Field(description="Cuts per second, or how the rhythm builds.")
    transitions: str
    music: Music | None = None
    sound_design: tuple[str, ...] = Field(
        default=(), description="Effects, like 'whoosh on reveal'."
    )
