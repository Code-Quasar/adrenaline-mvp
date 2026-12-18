"""Typed identifiers.

Identifiers are UUIDv7: unique without coordination and roughly time-ordered,
which keeps primary-key indexes compact.
"""

from typing import NewType
from uuid import UUID, uuid7

UserId = NewType("UserId", UUID)
WorkspaceId = NewType("WorkspaceId", UUID)
BrandId = NewType("BrandId", UUID)


def new_id() -> UUID:
    return uuid7()
