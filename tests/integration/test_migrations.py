from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from pydantic import SecretStr
from sqlalchemy import Connection, inspect

from adrenaline.db import migrate
from adrenaline.db.base import Base
from adrenaline.db.models import import_all_models
from adrenaline.db.session import create_engine


def _drift(connection: Connection) -> list[object]:
    import_all_models()
    context = MigrationContext.configure(connection, opts={"compare_type": True})
    return list(compare_metadata(context, Base.metadata))


def _tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names()) - {"alembic_version"}


async def test_migrations_match_models_and_reverse_cleanly(empty_database: str) -> None:
    engine = create_engine(SecretStr(empty_database))
    try:
        await migrate.upgrade(engine)
        async with engine.connect() as connection:
            assert await connection.run_sync(_drift) == []
            assert await connection.run_sync(_tables) == {
                "workspaces",
                "memberships",
                "brands",
                "generation_attempts",
                "attempt_events",
            }

        await migrate.downgrade(engine, "base")
        async with engine.connect() as connection:
            assert await connection.run_sync(_tables) == set()

        await migrate.upgrade(engine)
    finally:
        await engine.dispose()
