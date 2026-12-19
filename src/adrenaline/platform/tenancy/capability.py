"""Workspaces and brands, built for a running engine."""

from adrenaline.kernel.factory import Kernel
from adrenaline.platform.db.capability import Database
from adrenaline.platform.tenancy.service import TenancyService


def build(kernel: Kernel) -> TenancyService:
    return TenancyService(kernel.get("platform.db", Database).sessions)
