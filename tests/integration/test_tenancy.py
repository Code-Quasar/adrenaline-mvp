from uuid import uuid4

import pytest
from pydantic import ValidationError

from adrenaline.core.actor import Role
from adrenaline.core.errors import AccessDeniedError, ConflictError, NotFoundError
from adrenaline.core.ids import BrandId, UserId
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.tenancy.records import BrandDraft
from adrenaline.platform.tenancy.service import TenancyService

DARIJA_BRAND = BrandDraft(name="Blendi", market="TN", language="aeb", currency="TND")


def new_user() -> UserId:
    return UserId(uuid4())


@pytest.fixture
def tenancy(sessions: SessionFactory) -> TenancyService:
    return TenancyService(sessions)


async def test_creator_owns_the_workspace(tenancy: TenancyService) -> None:
    user = new_user()
    actor = await tenancy.create_workspace(user, "  Blendi Store  ")
    assert actor.role is Role.OWNER
    assert await tenancy.resolve_actor(user, actor.workspace_id) == actor


async def test_non_members_cannot_act(tenancy: TenancyService) -> None:
    owner = await tenancy.create_workspace(new_user(), "Shop")
    with pytest.raises(AccessDeniedError):
        await tenancy.resolve_actor(new_user(), owner.workspace_id)


async def test_blank_workspace_names_are_rejected(tenancy: TenancyService) -> None:
    with pytest.raises(ValidationError):
        await tenancy.create_workspace(new_user(), "   ")


async def test_brands_are_scoped_to_their_workspace(tenancy: TenancyService) -> None:
    alice = await tenancy.create_workspace(new_user(), "Alice")
    bob = await tenancy.create_workspace(new_user(), "Bob")

    brand = await tenancy.create_brand(alice, DARIJA_BRAND)
    assert (brand.market, brand.language, brand.currency) == ("TN", "aeb", "TND")
    assert [b.id for b in await tenancy.list_brands(alice)] == [brand.id]
    assert await tenancy.get_brand(alice, brand.id) == brand

    assert await tenancy.list_brands(bob) == []
    with pytest.raises(NotFoundError):
        await tenancy.get_brand(bob, brand.id)
    with pytest.raises(NotFoundError):
        await tenancy.get_brand(alice, BrandId(uuid4()))


async def test_brand_names_are_unique_per_workspace(tenancy: TenancyService) -> None:
    alice = await tenancy.create_workspace(new_user(), "Alice")
    bob = await tenancy.create_workspace(new_user(), "Bob")
    await tenancy.create_brand(alice, DARIJA_BRAND)
    with pytest.raises(ConflictError):
        await tenancy.create_brand(alice, DARIJA_BRAND)
    await tenancy.create_brand(bob, DARIJA_BRAND)


@pytest.mark.parametrize(
    "field", [{"market": "tn"}, {"currency": "DT"}, {"language": "Tunisian"}, {"name": ""}]
)
def test_brand_drafts_validate_codes(field: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        BrandDraft.model_validate({**DARIJA_BRAND.model_dump(), **field})
