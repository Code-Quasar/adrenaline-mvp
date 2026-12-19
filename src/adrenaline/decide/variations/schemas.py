"""Decide > Variations: what changes between the versions of this ad."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Axis(StrEnum):
    HOOK = "hook"
    CTA = "cta"
    CAST = "cast"
    FORMAT = "format"
    MUSIC = "music"
    ASPECT_RATIO = "aspect_ratio"


class Variations(FrozenSchema):
    axes: tuple[Axis, ...] = ()
    count: int = Field(default=1, ge=1, le=10)
