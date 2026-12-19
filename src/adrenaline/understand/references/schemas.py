"""What Understand > References hands on: what to take from each reference the merchant gave."""

from enum import StrEnum
from typing import Self

from pydantic import Field, model_validator

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class ReferenceKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    AD_URL = "ad_url"


class Aspect(StrEnum):
    """The part of a reference the merchant wants carried over."""

    STYLE = "style"
    CAST = "cast"
    ENVIRONMENT = "environment"
    HOOK = "hook"
    EDIT = "edit"
    MUSIC = "music"
    PRODUCT_SHOTS = "product_shots"


class Reference(FrozenSchema):
    kind: ReferenceKind
    key: MediaKey | None = None
    url: str | None = None
    take: tuple[Aspect, ...] = Field(min_length=1)
    notes: str | None = None

    @model_validator(mode="after")
    def _located(self) -> Self:
        if (self.key is None) == (self.url is None):
            raise ValueError("a reference has a stored file (key) or a url, not both")
        return self
