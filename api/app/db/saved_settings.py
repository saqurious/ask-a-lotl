"""Read and write the settings saved from the Admin page."""
from sqlalchemy import delete, select

from app.db.engine import Database
from app.db.models import AppSetting, now


async def load(db: Database) -> dict[str, tuple]:
    """Each saved name, with its value and when it was saved."""
    async with db.sessions() as session:
        rows = await session.scalars(select(AppSetting))
        return {row.name: (row.value, row.updated_at) for row in rows}


async def write(db: Database, put: dict[str, str], remove: list[str]) -> None:
    async with db.sessions.begin() as session:
        if remove:
            await session.execute(delete(AppSetting).where(AppSetting.name.in_(remove)))
        for name, value in put.items():
            await session.merge(AppSetting(name=name, value=value, updated_at=now()))
