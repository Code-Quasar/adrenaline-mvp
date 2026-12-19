"""Make > Sound effects: the effects each scene asks for, and the licensed sounds found."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class SceneSounds(FrozenSchema):
    scene: str
    cues: tuple[str, ...] = Field(min_length=1, description="What is heard, in a few words each.")
    seconds: float = Field(gt=0, description="How long the scene plays; no effect runs longer.")


class SoundBrief(FrozenSchema):
    scenes: tuple[SceneSounds, ...] = ()


class Effect(FrozenSchema):
    """One sound found for one cue, stored in the workspace, with the credit it needs."""

    scene: str
    cue: str
    key: MediaKey
    seconds: float = Field(gt=0)
    credit: str = Field(description="Title, author, source and licence.")
    attribution_required: bool


class SoundEffects(FrozenSchema):
    effects: tuple[Effect, ...] = ()
    missing: tuple[str, ...] = Field(
        default=(), description="Cues nothing usable was found for, as 'scene: cue'."
    )
    note: str | None = None

    def for_scene(self, scene: str) -> tuple[Effect, ...]:
        return tuple(effect for effect in self.effects if effect.scene == scene)
