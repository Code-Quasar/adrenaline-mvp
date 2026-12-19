"""Tenancy tables.

Users are not stored here: identity comes from Supabase Auth, and a
membership refers to the authenticated user's id.
"""

from uuid import UUID

from sqlalchemy import Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from adrenaline.core.actor import Role
from adrenaline.platform.db.base import Base, CreatedAtMixin, IdMixin


def _values(roles: type[Role]) -> list[str]:
    return [role.value for role in roles]


class Workspace(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(200))


class Membership(CreatedAtMixin, Base):
    __tablename__ = "memberships"

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            native_enum=False,
            length=20,
            values_callable=_values,
        )
    )


class Brand(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "brands"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    # Indexed by the (workspace_id, name) unique constraint.
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    market: Mapped[str] = mapped_column(String(2))
    language: Mapped[str] = mapped_column(String(35))
    currency: Mapped[str] = mapped_column(String(3))
