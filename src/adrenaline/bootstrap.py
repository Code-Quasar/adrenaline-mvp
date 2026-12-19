"""Composition root: the one place that turns settings into a running engine.

Entry points (the API process, the lab, scripts) call `build_engine` once and
ask the engine for the capabilities they use, and run feature calls through
`engine.pipeline`, the middleware chain. Each capability's own `build`
factory decides how it is constructed; nothing else reads secrets or
constructs provider clients.
"""

from adrenaline.core.settings import Settings
from adrenaline.kernel.factory import Engine, EngineBuilder


def build_engine(settings: Settings, *, configure_logs: bool = True) -> Engine:
    return (
        EngineBuilder(settings)
        .with_logging(configure_logs)
        .preload("platform.db", "middleware.cost", "platform.skills")
        .build()
    )
