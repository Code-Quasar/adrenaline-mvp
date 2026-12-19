"""Evaluate > Score: how good it is, criterion by criterion."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Criterion(StrEnum):
    HOOK_STRENGTH = "hook_strength"
    CLARITY = "clarity"
    PRODUCT_FIDELITY = "product_fidelity"
    BRAND_FIT = "brand_fit"
    PACING = "pacing"
    PLATFORM_FIT = "platform_fit"


class Score(FrozenSchema):
    criterion: Criterion
    value: int = Field(ge=0, le=10)
    why: str
