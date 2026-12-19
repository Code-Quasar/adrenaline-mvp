import asyncio
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from adrenaline.platform.db import migrate
from adrenaline.platform.db.session import SessionFactory, create_engine, create_session_factory
from tests.postgres import postgres_url, unavailable_reason


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    reason = unavailable_reason()
    for item in items:
        if "tests/integration" in str(item.path):
            item.add_marker(pytest.mark.integration)
            if reason:
                item.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(scope="session")
def server_url() -> Iterator[str]:
    with postgres_url() as url:
        yield url


async def _create_database(server: str) -> str:
    name = f"test_{uuid4().hex[:12]}"
    admin = create_async_engine(server, isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        await connection.execute(text(f'CREATE DATABASE "{name}"'))
    await admin.dispose()
    return make_url(server).set(database=name).render_as_string(hide_password=False)


@pytest.fixture
async def empty_database(server_url: str) -> str:
    """A new, unmigrated database."""
    return await _create_database(server_url)


@pytest.fixture(scope="session")
def migrated_url(server_url: str) -> str:
    """One database migrated to head, shared by tests that isolate by tenant."""

    async def prepare() -> str:
        url = await _create_database(server_url)
        engine = create_engine(SecretStr(url))
        await migrate.upgrade(engine)
        await engine.dispose()
        return url

    return asyncio.run(prepare())


@pytest.fixture
async def engine(migrated_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(SecretStr(migrated_url))
    yield engine
    await engine.dispose()


@pytest.fixture
def sessions(engine: AsyncEngine) -> SessionFactory:
    return create_session_factory(engine)
