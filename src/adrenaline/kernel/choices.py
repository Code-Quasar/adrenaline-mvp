"""A creative setting's value, with who chose it and whether it may change.

Every section of a handoff that a merchant can steer is a `SettingValue`: the
engine proposes, the merchant (or a reference, or a library pick) may set it,
and a locked value is never replaced by a later proposal. Features never
resolve this themselves; `resolve` is the one rule, and the settings middleware
applies it.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from adrenaline.kernel.contract import FrozenSchema


class Source(StrEnum):
    """Where a value came from."""

    AUTO = "auto"  # the engine proposed it
    MERCHANT = "merchant"  # the merchant typed or picked it
    REFERENCE = "reference"  # a tool read it from a reference (an image, an ad)
    LIBRARY = "library"  # a tool picked it from a library (music, sound, voices)


class SettingValue[T](FrozenSchema):
    value: T
    source: Source = Source.AUTO
    locked: bool = False
    # Why this value, in a line the merchant can read: the engine's reason, or the reference.
    note: str | None = None


def auto[T](value: T, note: str | None = None) -> SettingValue[T]:
    return SettingValue[T](value=value, note=note)


def resolve[T](
    proposed: T, given: SettingValue[T] | None, note: str | None = None
) -> SettingValue[T]:
    """The value that stands: a locked given value always; otherwise the engine's proposal.

    An unlocked given value is a preference: it goes into the model's context,
    and the model's answer replaces it.
    """
    if given is not None and given.locked:
        return given
    return auto(proposed, note)


def locked_names(values: Mapping[str, SettingValue[Any] | None]) -> list[str]:
    """Names of the settings the engine must not change, for a model's instructions."""
    return [name for name, value in values.items() if value is not None and value.locked]
