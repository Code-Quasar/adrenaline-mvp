"""Decide > Cast: who appears. Empty for an ad that shows only the product."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class Role(StrEnum):
    PRESENTER = "presenter"
    CUSTOMER = "customer"
    HANDS_ONLY = "hands_only"
    EXTRA = "extra"


class Person(FrozenSchema):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    role: Role
    age_range: str = Field(description="Like '25-35'.")
    look: str = Field(description="Appearance, concrete enough to draw the same person every time.")
    wardrobe: str
    energy: str = Field(description="How they come across: calm expert, excited friend...")
    reference: MediaKey | None = Field(default=None, description="A photo to match, if given.")


class Cast(FrozenSchema):
    people: tuple[Person, ...] = ()

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [person.id for person in self.people]
        if len(set(ids)) != len(ids):
            raise ValueError("person ids must be unique")
        return self

    def ids(self) -> set[str]:
        return {person.id for person in self.people}
