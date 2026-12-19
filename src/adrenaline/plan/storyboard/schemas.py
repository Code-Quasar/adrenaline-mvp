"""Plan > Storyboard: the script as scenes, each one thing to render."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.decide.handoff import CreativeBrief
from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.understand.handoff import Understanding


class Render(StrEnum):
    """What a scene becomes."""

    CLIP = "clip"  # a generated video clip
    STILL = "still"  # a generated image, moved in the edit
    PRODUCT_COMPOSITE = "product_composite"  # the real product photo placed in a scene
    END_CARD = "end_card"  # logo and call to action, composed, not generated


class Framing(StrEnum):
    EXTREME_CLOSE = "extreme_close"
    CLOSE = "close"
    MEDIUM = "medium"
    WIDE = "wide"


class Motion(StrEnum):
    STATIC = "static"
    PUSH_IN = "push_in"
    PULL_OUT = "pull_out"
    PAN = "pan"
    HANDHELD = "handheld"
    ORBIT = "orbit"


class Shot(FrozenSchema):
    framing: Framing
    motion: Motion
    angle: str | None = None


class Scene(FrozenSchema):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    beats: tuple[str, ...] = Field(min_length=1, description="The script beats this scene plays.")
    render: Render
    duration_s: float = Field(gt=0, le=15)
    shot: Shot
    action: str
    cast: tuple[str, ...] = ()
    shows_product: bool = Field(
        default=False, description="The product is in frame; it is drawn from its photos."
    )
    product_shot: str | None = Field(
        default=None, description="A product shot id, if it shows one."
    )
    voiceover: str | None = None
    on_screen_text: str | None = None
    sounds: tuple[str, ...] = Field(
        default=(),
        description="Sound effects heard in this scene, a few English words each, like "
        "'blender motor whir' or 'ice cubes clink'.",
    )
    references: tuple[MediaKey, ...] = ()


class Storyboard(FrozenSchema):
    scenes: tuple[Scene, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [scene.id for scene in self.scenes]
        if len(set(ids)) != len(ids):
            raise ValueError("scene ids must be unique")
        return self

    @property
    def duration_s(self) -> float:
        return sum(scene.duration_s for scene in self.scenes)

    def ids(self) -> set[str]:
        return {scene.id for scene in self.scenes}


class StoryboardBrief(FrozenSchema):
    """What the storyboard is drawn from: the product, one creative brief, and what can be made."""

    understanding: Understanding
    brief: CreativeBrief
    renders: tuple[Render, ...] = Field(
        min_length=1, description="What a scene can become today; nothing else may be used."
    )
