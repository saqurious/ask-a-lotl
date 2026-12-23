"""Open the database and bring its schema up to date."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import event, select
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.db.models import User

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def _upgrade(connection: Connection) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


class Database:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    async def open(cls, url: str) -> "Database":
        parsed = make_url(url)
        is_file = parsed.get_backend_name() == "sqlite" and parsed.database
        if is_file:
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        # Parameters hold what users typed, so they are kept out of error messages.
        engine = create_async_engine(parsed, hide_parameters=True)
        if engine.dialect.name == "sqlite":
            @event.listens_for(engine.sync_engine, "connect")
            def enforce_foreign_keys(connection, _record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
        try:
            async with engine.begin() as connection:
                await connection.run_sync(_upgrade)
        except Exception:
            await engine.dispose()
            raise
        return cls(engine)

    async def user_id(self, subject: str):
        """The row for this person, made the first time they are seen."""
        async with self.sessions.begin() as session:
            user = await session.scalar(select(User).where(User.external_subject == subject))
            if user is None:
                user = User(external_subject=subject)
                session.add(user)
                await session.flush()
            return user.id

    async def close(self) -> None:
        await self.engine.dispose()
