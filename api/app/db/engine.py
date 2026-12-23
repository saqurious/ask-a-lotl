"""Open the database and bring its schema up to date."""
import asyncio
import logging
import ssl
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import event, select
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db import azure_sql
from app.db.entra import password_source
from app.db.models import User

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
log = logging.getLogger(__name__)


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
    async def open(cls, url: str, auth: str = "url") -> "Database":
        """`auth` "entra" signs in with a token from Azure instead of a password, over
        verified TLS. SQLite, Azure SQL and PostgreSQL URLs are understood.
        """
        parsed = make_url(url)
        options: dict = {}
        if parsed.get_backend_name() == "sqlite":
            if parsed.database:
                Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        elif parsed.get_backend_name() == "mssql":
            # No pool: a free Azure SQL database only pauses once every connection is closed,
            # and it is billed from its monthly allowance while it is awake.
            options = {"poolclass": NullPool, "async_creator": azure_sql.creator(parsed, auth)}
        else:
            connect: dict = {"timeout": 15}
            if auth == "entra":
                connect |= {"password": password_source(), "ssl": ssl.create_default_context()}
            # Azure drops idle connections, so each one is checked before it is used.
            options = {"connect_args": connect, "pool_pre_ping": True, "pool_recycle": 1800}
        # Parameters hold what users typed, so they are kept out of error messages.
        engine = create_async_engine(parsed, hide_parameters=True, **options)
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


class DatabaseProvider:
    """Opens the database when first needed, and tries again after a failure.

    A database that was not ready when the API started does not need a restart.
    """

    def __init__(self, url: str, auth: str = "url"):
        self.url, self.auth = url, auth
        self.db: Database | None = None
        self._lock = asyncio.Lock()

    async def get(self) -> Database | None:
        async with self._lock:
            if self.db is None:
                try:
                    self.db = await Database.open(self.url, self.auth)
                except Exception:
                    log.exception("could not open the database")
        return self.db

    async def close(self) -> None:
        if self.db:
            await self.db.close()
            self.db = None
