"""Composition root: the one place that turns settings into a running kernel.

Entry points (the API process, the lab, scripts) call `build_kernel` once, ask
the kernel for the capabilities they use, and run steps through
`kernel.runner`, which wraps each in the middleware chain. Each capability's own `build`
factory decides how it is constructed; nothing else reads secrets or
constructs provider clients.
"""

from adrenaline.core.settings import Settings
from adrenaline.kernel.factory import Kernel, KernelBuilder


def build_kernel(settings: Settings, *, configure_logs: bool = True) -> Kernel:
    return (
        KernelBuilder(settings)
        .with_logging(configure_logs)
        .preload("platform.db", "middleware.cost", "platform.skills")
        .build()
    )
