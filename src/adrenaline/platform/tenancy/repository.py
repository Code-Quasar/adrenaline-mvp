"""Tenancy persistence. Tenant data is only reachable through an `Actor`."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adrenaline.core.actor import Actor, Role
from adrenaline.core.ids import BrandId, UserId, WorkspaceId
from adrenaline.platform.tenancy.models import Brand, Membership, Workspace
from adrenaline.platform.tenancy.records import BrandDraft


class TenancyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_workspace(self, name: str) -> Workspace:
        workspace = Workspace(name=name)
        self._session.add(workspace)
        await self._session.flush()
        return workspace

    async def add_membership(self, workspace_id: WorkspaceId, user_id: UserId, role: Role) -> None:
        self._session.add(Membership(workspace_id=workspace_id, user_id=user_id, role=role))
        await self._session.flush()

    async def find_membership(
        self, user_id: UserId, workspace_id: WorkspaceId
    ) -> Membership | None:
        return await self._session.get(Membership, (workspace_id, user_id))

    async def memberships_of(self, user_id: UserId) -> list[Membership]:
        query = (
            select(Membership).where(Membership.user_id == user_id).order_by(Membership.created_at)
        )
        return list(await self._session.scalars(query))

    async def add_brand(self, actor: Actor, draft: BrandDraft) -> Brand:
        brand = Brand(workspace_id=actor.workspace_id, **draft.model_dump())
        self._session.add(brand)
        await self._session.flush()
        await self._session.refresh(brand)
        return brand

    async def list_brands(self, actor: Actor) -> list[Brand]:
        query = (
            select(Brand)
            .where(Brand.workspace_id == actor.workspace_id)
            .order_by(Brand.created_at, Brand.id)
        )
        return list(await self._session.scalars(query))

    async def get_brand(self, actor: Actor, brand_id: BrandId) -> Brand | None:
        query = select(Brand).where(Brand.id == brand_id, Brand.workspace_id == actor.workspace_id)
        return await self._session.scalar(query)
