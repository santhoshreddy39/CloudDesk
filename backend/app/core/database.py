from collections.abc import AsyncIterator
from pathlib import Path

from app.core.config import get_settings
from app.models.entities import Base
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def _enable_sqlite_foreign_keys(
    dbapi_connection: object,
    connection_record: object,
) -> None:
    del connection_record
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def create_database_engine(database_url: str | None = None) -> AsyncEngine:
    resolved_url = get_settings().database_url if database_url is None else database_url
    if not resolved_url.strip():
        raise ValueError("DATABASE_URL must not be empty")

    engine = create_async_engine(resolved_url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        event.listen(engine.sync_engine, "connect", _enable_sqlite_foreign_keys)
    return engine


engine = create_database_engine()
AsyncSessionFactory = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionFactory() as session:
        yield session


async def create_tables(target_engine: AsyncEngine = engine) -> None:
    if target_engine.dialect.name != "sqlite":
        raise RuntimeError(
            "PostgreSQL tables must be managed through database migrations"
        )
    database_path = target_engine.url.database
    if database_path and database_path != ":memory:" and not database_path.startswith(
        "file:"
    ):
        Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    async with target_engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def dispose_engine(target_engine: AsyncEngine = engine) -> None:
    await target_engine.dispose()
