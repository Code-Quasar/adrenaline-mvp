"""What Plan hands to Make: one brief turned into scenes, each routed and priced."""

from decimal import Decimal
from typing import Self

from pydantic import Field, model_validator

from adrenaline.decide.output.schemas import AspectRatio
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.plan.continuity.schemas import Continuity
from adrenaline.plan.router.schemas import Route
from adrenaline.plan.storyboard.schemas import Storyboard


class ProductionPlan(FrozenSchema):
    variant: str = Field(description="The brief this plan makes.")
    aspect_ratio: AspectRatio = Field(
        default="9:16", description="The frame every scene is made in."
    )
    storyboard: Storyboard
    continuity: Continuity = Continuity()
    routes: tuple[Route, ...]

    @model_validator(mode="after")
    def _complete(self) -> Self:
        scenes = self.storyboard.ids()
        routed = [route.scene for route in self.routes]
        if sorted(routed) != sorted(scenes):
            raise ValueError("every scene needs exactly one route")
        people = {identity.person for identity in self.continuity.identities}
        for scene in self.storyboard.scenes:
            unknown = set(scene.cast) - people
            if unknown:
                raise ValueError(f"scene {scene.id} casts {sorted(unknown)}, who have no identity")
        order = [scene.id for scene in self.storyboard.scenes]
        for link in self.continuity.links:
            if link.after not in scenes or link.scene not in scenes:
                raise ValueError(f"link {link.after} -> {link.scene} names an unknown scene")
            if order.index(link.after) >= order.index(link.scene):
                raise ValueError(f"{link.scene} cannot start from {link.after}, which comes later")
        return self

    @property
    def estimate_usd(self) -> Decimal:
        return sum((route.estimate_usd for route in self.routes), Decimal(0))
