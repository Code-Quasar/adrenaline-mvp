"""What Decide hands to Plan: one variant of the ad, every creative choice made.

Each section is a `SettingValue`, so the brief says who chose it and whether it
is locked. Strategy, hook, format, script and output are always decided; a
section left `None` is not decided yet, and the branches after Decide use
their own default for it. The checks here are the ones no single feature can
make, because they span sections.
"""

from typing import Self

from pydantic import Field, model_validator

from adrenaline.decide.captions.schemas import Captions
from adrenaline.decide.cast.schemas import Cast
from adrenaline.decide.edit.schemas import Edit
from adrenaline.decide.environment.schemas import Environment
from adrenaline.decide.format.schemas import Format
from adrenaline.decide.hook.schemas import Hook
from adrenaline.decide.offer.schemas import Offer
from adrenaline.decide.output.schemas import Output
from adrenaline.decide.product_shots.schemas import ProductShots
from adrenaline.decide.proof.schemas import Proof
from adrenaline.decide.script.schemas import Script
from adrenaline.decide.strategy.schemas import Strategy
from adrenaline.decide.style.schemas import Style
from adrenaline.decide.variations.schemas import Variations
from adrenaline.decide.voice.schemas import Delivery, Voice
from adrenaline.kernel.choices import SettingValue
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.handoff import Understanding

# How far the script may run from the format's length, in seconds.
DURATION_SLACK_S = 1.5


class CreativeBrief(FrozenSchema):
    variant: str = Field(default="a", pattern=r"^[a-z0-9_]+$")
    strategy: SettingValue[Strategy]
    hook: SettingValue[Hook]
    format: SettingValue[Format]
    script: SettingValue[Script]
    output: SettingValue[Output]
    offer: SettingValue[Offer] | None = None
    proof: SettingValue[Proof] | None = None
    cast: SettingValue[Cast] | None = None
    voice: SettingValue[Voice] | None = None
    environment: SettingValue[Environment] | None = None
    style: SettingValue[Style] | None = None
    product_shots: SettingValue[ProductShots] | None = None
    edit: SettingValue[Edit] | None = None
    captions: SettingValue[Captions] | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        script, format_ = self.script.value, self.format.value
        if abs(script.duration_s - format_.duration_s) > DURATION_SLACK_S:
            raise ValueError(
                f"the script runs {script.duration_s:g}s but the format is {format_.duration_s}s"
            )
        people = self.cast.value.ids() if self.cast is not None else set[str]()
        for beat in script.beats:
            unknown = set(beat.cast) - people
            if unknown:
                raise ValueError(f"beat {beat.id} casts {sorted(unknown)}, who are not in the cast")
        if self.voice is None:
            return self
        speaks = any(beat.voiceover for beat in script.beats)
        if speaks and self.voice.value.delivery is Delivery.NONE:
            raise ValueError("the script has voiceover but the voice delivery is none")
        if self.voice.value.delivery is Delivery.ON_CAMERA and not people:
            raise ValueError("an on-camera voice needs someone in the cast")
        return self

    def locked(self) -> list[str]:
        """Sections the engine must keep as they are."""
        return [name for name, value in self if isinstance(value, SettingValue) and value.locked]


class Decision(FrozenSchema):
    """Everything Decide hands on: one brief per variant, and what it was decided from."""

    understanding: Understanding
    variations: SettingValue[Variations]
    briefs: tuple[CreativeBrief, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_per_variant(self) -> Self:
        names = [brief.variant for brief in self.briefs]
        if len(set(names)) != len(names):
            raise ValueError("variant names must be unique")
        if len(self.briefs) != self.variations.value.count:
            raise ValueError(f"{self.variations.value.count} variations asked, {len(names)} briefs")
        return self
