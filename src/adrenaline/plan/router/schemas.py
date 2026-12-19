"""Plan > Router: which engine node and model make each scene."""

from decimal import Decimal

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Route(FrozenSchema):
    scene: str
    node: str = Field(description="The make node that renders it, like 'make.video'.")
    model: str | None = Field(default=None, description="A catalog model id; null when composed.")
    estimate_usd: Decimal = Field(ge=0)
