"""Helpers for tests of capabilities: a kernel that can never reach a real service."""

from adrenaline.core.settings import Settings
from adrenaline.kernel.factory import Kernel, KernelBuilder

# A database URL on port 1: building is safe, connecting fails immediately.
OFFLINE_DATABASE_URL = "postgresql+psycopg://app:pw@127.0.0.1:1/never-connected"


def offline_kernel(**settings: object) -> Kernel:
    # Cuts are drawn with ffmpeg unless a test asks for the Remotion editor: it is slower.
    config = Settings.model_validate(
        {"database_url": OFFLINE_DATABASE_URL, "editor_root": None, **settings}
    )
    return KernelBuilder(config).with_logging(False).build()
