"""Tenancy use cases: create workspaces, resolve actors, manage brands."""

from pydantic import TypeAdapter
from sqlalchemy.exc import IntegrityError

from adrenaline.core.actor import Actor, Role
from adrenaline.core.errors import AccessDeniedError, ConflictError, NotFoundError
from adrenaline.core.ids import BrandId, UserId, WorkspaceId
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.tenancy.models import Brand
from adrenaline.platform.tenancy.records import BrandDraft, BrandRecord, Name
from adrenaline.platform.tenancy.repository import TenancyRepository

_name = TypeAdapter(Name)


class TenancyService:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def create_workspace(self, owner: UserId, name: str) -> Actor:
        name = _name.validate_python(name)
        async with self._sessions.begin() as session:
            repository = TenancyRepository(session)
            workspace = await repository.add_workspace(name)
            workspace_id = WorkspaceId(workspace.id)
            await repository.add_membership(workspace_id, owner, Role.OWNER)
        return Actor(user_id=owner, workspace_id=workspace_id, role=Role.OWNER)

    async def resolve_actor(self, user_id: UserId, workspace_id: WorkspaceId) -> Actor:
        async with self._sessions() as session:
            membership = await TenancyRepository(session).find_membership(user_id, workspace_id)
        if membership is None:
            raise AccessDeniedError("not a member of this workspace")
        return Actor(user_id=user_id, workspace_id=workspace_id, role=membership.role)

    async def actors_for(self, user_id: UserId) -> list[Actor]:
        """Every workspace the user belongs to, oldest membership first."""
        async with self._sessions() as session:
            memberships = await TenancyRepository(session).memberships_of(user_id)
        return [
            Actor(user_id=user_id, workspace_id=WorkspaceId(m.workspace_id), role=m.role)
            for m in memberships
        ]

    async def create_brand(self, actor: Actor, draft: BrandDraft) -> BrandRecord:
        try:
            async with self._sessions.begin() as session:
                brand = await TenancyRepository(session).add_brand(actor, draft)
        except IntegrityError as error:
            raise ConflictError(f"a brand named {draft.name!r} already exists") from error
        return _record(brand)

    async def list_brands(self, actor: Actor) -> list[BrandRecord]:
        async with self._sessions() as session:
            brands = await TenancyRepository(session).list_brands(actor)
        return [_record(b) for b in brands]

    async def get_brand(self, actor: Actor, brand_id: BrandId) -> BrandRecord:
        async with self._sessions() as session:
            brand = await TenancyRepository(session).get_brand(actor, brand_id)
        if brand is None:
            # Same answer whether it is missing or another tenant's.
            raise NotFoundError("brand not found")
        return _record(brand)


def _record(brand: Brand) -> BrandRecord:
    return BrandRecord(
        id=BrandId(brand.id),
        workspace_id=WorkspaceId(brand.workspace_id),
        name=brand.name,
        market=brand.market,
        language=brand.language,
        currency=brand.currency,
        created_at=brand.created_at,
    )
