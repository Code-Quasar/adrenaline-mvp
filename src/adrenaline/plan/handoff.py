"""What Plan hands to Make: one brief turned into scenes, each routed and priced."""

from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from adrenaline.decide.output.schemas import AspectRatio
from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.plan.continuity.schemas import Continuity
from adrenaline.plan.router.schemas import Route
from adrenaline.plan.storyboard.schemas import Storyboard


class Direction(FrozenSchema):
    """What every scene shares, said the way a model is asked for it."""

    look: str | None = Field(
        default=None, description="Style, palette, grade, camera, place and light, in a line."
    )
    voice: str | None = Field(default=None, description="How spoken lines sound.")
    on_camera: bool = Field(default=False, description="Lines are spoken by someone in frame.")


class EndCardPlan(FrozenSchema):
    seconds: float = Field(gt=0, le=5)
    text: str | None = None
    logo: MediaKey | None = None
    colour: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class Cutting(FrozenSchema):
    """What the editor is told: the edit Decide asked for, the brand, the facts."""

    language: str
    pacing: str | None = None
    transitions: str | None = None
    caption_style: str | None = None
    brand_name: str | None = None
    tagline: str | None = None
    brand_colour: str | None = None
    product: str = Field(description="The product profile: the only source of facts.")


class Finish(FrozenSchema):
    """How the scenes become the files delivered: frames, captions, music, end card."""

    aspect_ratios: tuple[AspectRatio, ...] = Field(default=("9:16",), min_length=1)
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    captions: bool = True
    music: str | None = Field(default=None, description="The music's mood and energy, in words.")
    end_card: EndCardPlan | None = None
    cutting: Cutting | None = Field(default=None, description="What the editor works from.")


class ProductionPlan(FrozenSchema):
    variant: str = Field(description="The brief this plan makes.")
    aspect_ratio: AspectRatio = Field(
        default="9:16", description="The frame every scene is made in."
    )
    storyboard: Storyboard
    continuity: Continuity = Continuity()
    direction: Direction = Direction()
    finish: Finish = Finish()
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
