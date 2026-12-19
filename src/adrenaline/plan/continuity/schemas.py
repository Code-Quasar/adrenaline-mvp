"""Plan > Continuity: what keeps the same person, product and light across scenes."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class Identity(FrozenSchema):
    """One person's look, fixed once and passed to every scene they are in."""

    person: str
    keyframe: MediaKey | None = Field(default=None, description="Made first; null until made.")


class Link(FrozenSchema):
    """A scene that starts from the last frame of the one before it."""

    after: str
    scene: str


class Continuity(FrozenSchema):
    identities: tuple[Identity, ...] = ()
    product_references: tuple[MediaKey, ...] = ()
    links: tuple[Link, ...] = ()
