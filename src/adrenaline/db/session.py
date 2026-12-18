"""Engine and session factory construction."""

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

type SessionFactory = async_sessionmaker[AsyncSession]


def create_engine(url: SecretStr) -> AsyncEngine:
    return create_async_engine(url.get_secret_value(), pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> SessionFactory:
    # Services return plain records after commit; expiring would force lazy IO.
    return async_sessionmaker(engine, expire_on_commit=False)
