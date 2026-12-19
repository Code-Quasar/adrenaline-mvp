"""Evaluate > Critique: what is wrong, where, and how to fix it."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Category(StrEnum):
    PRODUCT_FIDELITY = "product_fidelity"  # the product looks wrong or changed
    BRAND = "brand"
    HOOK = "hook"
    SCRIPT = "script"
    CONTINUITY = "continuity"
    TECHNICAL = "technical"  # artefacts, wrong length or ratio, sync
    POLICY = "policy"  # a claim or image the platform or law would refuse


class Severity(StrEnum):
    BLOCKER = "blocker"  # cannot ship
    MAJOR = "major"  # should be redone
    MINOR = "minor"  # worth noting


class Issue(FrozenSchema):
    scene: str | None = Field(description="The scene at fault; null for the whole cut.")
    category: Category
    severity: Severity
    description: str
    fix: str | None = Field(default=None, description="What to change on the next attempt.")
