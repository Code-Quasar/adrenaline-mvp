"""What Understand > Audience hands on: who buys, and what moves them."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Awareness(StrEnum):
    """How much the viewer already knows (Schwartz's stages); it sets how the ad opens."""

    UNAWARE = "unaware"
    PROBLEM_AWARE = "problem_aware"
    SOLUTION_AWARE = "solution_aware"
    PRODUCT_AWARE = "product_aware"
    MOST_AWARE = "most_aware"


class Segment(FrozenSchema):
    name: str
    who: str
    pains: tuple[str, ...]
    desires: tuple[str, ...]
    words_they_use: tuple[str, ...] = ()
    awareness: Awareness


class Audience(FrozenSchema):
    segments: tuple[Segment, ...] = Field(min_length=1)
