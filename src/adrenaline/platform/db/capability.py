"""The database a running engine uses: one async engine and its session factory."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncEngine

from adrenaline.kernel.factory import Engine
from adrenaline.platform.db.session import SessionFactory, create_engine, create_session_factory


@dataclass(frozen=True, slots=True)
class Database:
    engine: AsyncEngine
    sessions: SessionFactory


def build(engine: Engine) -> Database:
    database = create_engine(engine.settings.database_url)
    engine.on_close(database.dispose)
    return Database(database, create_session_factory(database))
