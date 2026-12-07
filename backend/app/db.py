from importlib import import_module
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def make_engine(data_dir: Path) -> AsyncEngine:
    db_path = data_dir / "console.db"
    return create_async_engine(f"sqlite+aiosqlite:///{db_path}", hide_parameters=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_console_db(engine: AsyncEngine) -> None:
    import_module("app.auth.infrastructure.models")
    import_module("app.agents.infrastructure.models")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_engine(engine: AsyncEngine) -> None:
    await engine.dispose()
