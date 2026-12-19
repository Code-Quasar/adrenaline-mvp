"""The internal Lab workspace that developer tools (lab CLI, engine console) work in."""

from uuid import UUID

from adrenaline.core.actor import Actor
from adrenaline.core.ids import UserId
from adrenaline.platform.tenancy.service import TenancyService

LAB_USER = UserId(UUID("00000000-0000-4000-8000-00000000a1ab"))


async def lab_actor(tenancy: TenancyService) -> Actor:
    actors = await tenancy.actors_for(LAB_USER)
    return actors[0] if actors else await tenancy.create_workspace(LAB_USER, "Lab")
