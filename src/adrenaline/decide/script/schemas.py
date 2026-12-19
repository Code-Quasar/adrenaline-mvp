"""Decide > Script: the ad beat by beat; Plan turns beats into scenes."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.decide.format.schemas import Format
from adrenaline.decide.hook.schemas import Hook
from adrenaline.decide.strategy.schemas import Strategy
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.handoff import Understanding


class Purpose(StrEnum):
    HOOK = "hook"
    PROBLEM = "problem"
    SOLUTION = "solution"
    DEMO = "demo"
    PROOF = "proof"
    OFFER = "offer"
    CTA = "cta"


class Beat(FrozenSchema):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    purpose: Purpose
    action: str = Field(description="What happens on screen.")
    voiceover: str | None = None
    on_screen_text: str | None = None
    cast: tuple[str, ...] = Field(default=(), description="Ids of the people in this beat.")
    duration_s: float = Field(gt=0, le=15)


class Script(FrozenSchema):
    beats: tuple[Beat, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _well_formed(self) -> Self:
        ids = [beat.id for beat in self.beats]
        if len(set(ids)) != len(ids):
            raise ValueError("beat ids must be unique")
        if self.beats[0].purpose is not Purpose.HOOK:
            raise ValueError("the first beat is the hook")
        return self

    @property
    def duration_s(self) -> float:
        return sum(beat.duration_s for beat in self.beats)


class ScriptBrief(FrozenSchema):
    """What the script is written from: every choice made before it."""

    understanding: Understanding
    strategy: Strategy
    format: Format
    hook: Hook
