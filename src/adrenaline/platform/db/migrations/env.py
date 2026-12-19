"""Alembic environment.

Runs on a connection handed over by `adrenaline.platform.db.migrate`, or, from the
`alembic` CLI, on one opened from `ADRENALINE_DATABASE_URL`. The URL is never
stored in `alembic.ini`.
"""

import asyncio

from alembic import context
from sqlalchemy import Connection

from adrenaline.core.settings import Settings
from adrenaline.platform.db.base import Base
from adrenaline.platform.db.session import create_engine
from adrenaline.platform.db.tables import import_all_models

import_all_models()
target_metadata = Base.metadata
config = context.config


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_from_settings() -> None:
    engine = create_engine(Settings().database_url)  # pyright: ignore[reportCallIssue]
    async with engine.connect() as connection:
        await connection.run_sync(_run)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) migrations are not supported.")

shared = config.attributes.get("connection")
if isinstance(shared, Connection):
    _run(shared)
else:
    asyncio.run(_run_from_settings())
