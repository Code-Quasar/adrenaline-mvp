"""Decide > Product shots: how the product itself is shown."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class ShotKind(StrEnum):
    HERO = "hero"
    IN_USE = "in_use"
    DETAIL = "detail"
    PACKSHOT = "packshot"
    COMPARISON = "comparison"


class ProductShot(FrozenSchema):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    kind: ShotKind
    description: str
    must_show: tuple[str, ...] = Field(
        default=(), description="Details that must be visible and correct, from the product's look."
    )


class ProductShots(FrozenSchema):
    shots: tuple[ProductShot, ...] = Field(min_length=1)
