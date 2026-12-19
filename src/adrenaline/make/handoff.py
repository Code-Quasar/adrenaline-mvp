"""What Make hands to Evaluate: every scene rendered, and the cuts made from them."""

from typing import Self

from pydantic import Field, model_validator

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.make.composition.schemas import Cut, SceneMedia


class Production(FrozenSchema):
    variant: str
    scenes: tuple[SceneMedia, ...] = Field(min_length=1)
    cuts: tuple[Cut, ...] = ()

    @model_validator(mode="after")
    def _cuts_use_made_scenes(self) -> Self:
        made = {media.scene for media in self.scenes}
        for cut in self.cuts:
            missing = set(cut.scenes) - made
            if missing:
                raise ValueError(f"cut {cut.key} uses scenes never made: {sorted(missing)}")
        return self

    @property
    def simulated(self) -> bool:
        return any(media.simulated for media in self.scenes)
