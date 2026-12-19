"""Workspaces and brands, built for a running engine."""

from adrenaline.kernel.factory import Engine
from adrenaline.platform.db.capability import Database
from adrenaline.platform.tenancy.service import TenancyService


def build(engine: Engine) -> TenancyService:
    return TenancyService(engine.get("platform.db", Database).sessions)
