"""Helpers for tests of capabilities: an engine that can never reach a real service."""

from adrenaline.core.settings import Settings
from adrenaline.kernel.factory import Engine, EngineBuilder

# A database URL on port 1: building is safe, connecting fails immediately.
OFFLINE_DATABASE_URL = "postgresql+psycopg://app:pw@127.0.0.1:1/never-connected"


def offline_engine(**settings: object) -> Engine:
    config = Settings.model_validate({"database_url": OFFLINE_DATABASE_URL, **settings})
    return EngineBuilder(config).with_logging(False).build()
