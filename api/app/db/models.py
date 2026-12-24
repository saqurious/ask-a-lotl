"""Tables (design, section 5). Portable types: SQLite locally, Azure SQL or PostgreSQL in
Azure. Text uses the Unicode types, because SQL Server's others lose non-Latin characters.
"""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Double,
    ForeignKey,
    MetaData,
    Unicode,
    UnicodeText,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Json = JSON().with_variant(JSONB(), "postgresql")


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ix": "ix_%(table_name)s_%(column_0_name)s",
    })


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    external_subject: Mapped[str] = mapped_column(Unicode(255), unique=True)
    email: Mapped[str | None] = mapped_column(Unicode(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def _owner() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class Exploration(Base):
    __tablename__ = "explorations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = _owner()
    title: Mapped[str | None] = mapped_column(Unicode(120))  # empty: the map's hub is shown
    seed_terms: Mapped[list] = mapped_column(Json)
    current_version_id: Mapped[uuid.UUID | None]
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # empty: draft
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ExplorationVersion(Base):
    """One generated map. Never changed: generating again adds another."""

    __tablename__ = "exploration_versions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exploration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("explorations.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(Json)
    pool_hash: Mapped[str] = mapped_column(Unicode(24))
    model_version: Mapped[str] = mapped_column(Unicode(100))
    prompt_version: Mapped[str] = mapped_column(Unicode(20))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Candidate(Base):
    __tablename__ = "candidates"
    # Gap IDs repeat from one version to the next, so they are unique within a version.
    __table_args__ = (UniqueConstraint("version_id", "gap_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exploration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("explorations.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exploration_versions.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = _owner()
    gap_id: Mapped[str] = mapped_column(Unicode(16))
    title: Mapped[str] = mapped_column(UnicodeText)
    gap_text: Mapped[str] = mapped_column(UnicodeText)
    domain_tag: Mapped[str] = mapped_column(Unicode(200))
    theme: Mapped[str] = mapped_column(UnicodeText)
    source_work_ids: Mapped[list] = mapped_column(Json)
    status: Mapped[str] = mapped_column(Unicode(8), default="saved")  # saved or lead
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DailySpend(Base):
    __tablename__ = "daily_spend"

    day: Mapped[date] = mapped_column(primary_key=True)  # UTC
    llm_cost_usd: Mapped[float] = mapped_column(Double)


class AppSetting(Base):
    """A setting saved from the Admin page. See app/runtime.py."""

    __tablename__ = "app_settings"

    name: Mapped[str] = mapped_column(Unicode(64), primary_key=True)
    value: Mapped[str] = mapped_column(UnicodeText)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
