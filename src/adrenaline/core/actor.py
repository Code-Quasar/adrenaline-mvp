"""The authenticated user acting inside one workspace.

Every repository read or write of tenant data takes an `Actor`, so tenant
scoping is decided once, when the actor is resolved, and cannot be forgotten
by an individual query.
"""

from dataclasses import dataclass
from enum import StrEnum

from adrenaline.core.ids import UserId, WorkspaceId


class Role(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


@dataclass(frozen=True, slots=True)
class Actor:
    user_id: UserId
    workspace_id: WorkspaceId
    role: Role
