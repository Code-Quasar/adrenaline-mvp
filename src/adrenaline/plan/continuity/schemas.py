"""Plan > Continuity: what keeps the same person, product and light across scenes."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.plan.storyboard.schemas import Storyboard
from adrenaline.understand.handoff import Understanding


class Identity(FrozenSchema):
    """One person's look, fixed once and passed to every scene they are in."""

    person: str
    look: str = Field(
        description="Age, face, hair, build and wardrobe, concrete enough to draw the same "
        "person in every scene."
    )
    keyframe: MediaKey | None = Field(default=None, description="Made first; null until made.")


class Link(FrozenSchema):
    """A scene that starts from the last frame of the one before it."""

    after: str
    scene: str


class Continuity(FrozenSchema):
    identities: tuple[Identity, ...] = ()
    product_references: tuple[MediaKey, ...] = ()
    links: tuple[Link, ...] = ()


class ContinuityBrief(FrozenSchema):
    """What must stay the same, read from the storyboard and what is known of the product."""

    understanding: Understanding
    storyboard: Storyboard
    people: tuple[str, ...] = Field(
        description="Every person id the scenes cast; each needs a look."
    )
