"""The Engine Console, built from the engine's capabilities and its middleware chain."""

from adrenaline.kernel.factory import Kernel
from adrenaline.make.image.capability import ImageStep
from adrenaline.make.video.capability import VideoStep
from adrenaline.middleware.cost.capability import CostMiddleware
from adrenaline.middleware.ledger.capability import Ledger
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import ModelCatalog
from adrenaline.platform.db.capability import Database
from adrenaline.platform.tenancy.service import TenancyService
from adrenaline.studio.api.console import Console


def build(kernel: Kernel) -> Console:
    return Console(
        settings=kernel.settings,
        sessions=kernel.get("platform.db", Database).sessions,
        models=kernel.get("platform.catalog", ModelCatalog),
        cost=kernel.get("middleware.cost", CostMiddleware),
        attempts=kernel.get("middleware.ledger", Ledger).recorder,
        runner=kernel.runner,
        media=kernel.get("platform.assets", LocalMediaStore),
        tenancy=kernel.get("platform.tenancy", TenancyService),
        keyframes=kernel.get("make.image", ImageStep),
        clips=kernel.get("make.video", VideoStep),
    )
