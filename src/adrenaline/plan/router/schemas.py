"""Plan > Router: which engine node and model make each scene."""

from decimal import Decimal

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.plan.storyboard.schemas import Storyboard


class Route(FrozenSchema):
    scene: str
    node: str = Field(description="The make node that renders it, like 'make.video'.")
    model: str | None = Field(default=None, description="A catalog model id; null when composed.")
    estimate_usd: Decimal = Field(default=Decimal(0), ge=0)


class RouterBrief(FrozenSchema):
    """The scenes to route."""

    storyboard: Storyboard


class Routing(FrozenSchema):
    """Which node and model make each scene. Prices are added when Make quotes them."""

    routes: tuple[Route, ...] = Field(min_length=1)
