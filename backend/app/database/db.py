from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, get_settings
from app.database.models import Base


class DatabaseManager:
    """Async SQLAlchemy database manager (SQLite for MVP, migration-friendly)."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            echo=False,
            future=True,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def init_db(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()


_default_db: DatabaseManager | None = None


def get_db_manager(settings: Settings | None = None) -> DatabaseManager:
    global _default_db
    if _default_db is None:
        cfg = settings or get_settings()
        _default_db = DatabaseManager(cfg.database_url)
    return _default_db
