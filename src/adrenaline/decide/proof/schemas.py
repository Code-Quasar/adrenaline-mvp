"""Decide > Proof: the evidence the ad shows. Only proof the source states."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Proof(FrozenSchema):
    points: tuple[str, ...] = Field(
        default=(), description="Each one taken from the product profile's proof points."
    )
