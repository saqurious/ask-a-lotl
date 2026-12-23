"""Every query on explorations and candidates. Each is limited to one user."""
import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import Database
from app.db.models import Candidate, Exploration, ExplorationVersion, now


class NotFound(Exception):
    pass


async def _owned(session: AsyncSession, user_id: uuid.UUID, exploration_id: uuid.UUID):
    found = await session.get(Exploration, exploration_id)
    if found is None or found.user_id != user_id:
        raise NotFound("No such exploration.")
    return found


async def _candidate(session: AsyncSession, user_id: uuid.UUID, candidate_id: uuid.UUID):
    found = await session.get(Candidate, candidate_id)
    if found is None or found.user_id != user_id:
        raise NotFound("No such candidate.")
    return found


async def _candidates(session: AsyncSession, exploration_id: uuid.UUID) -> list[dict]:
    rows = await session.execute(
        select(Candidate, ExplorationVersion.snapshot)
        .join(ExplorationVersion, ExplorationVersion.id == Candidate.version_id)
        .where(Candidate.exploration_id == exploration_id)
        .order_by(Candidate.added_at))
    return [_candidate_out(candidate, snapshot) for candidate, snapshot in rows]


def _candidate_out(candidate: Candidate, snapshot: dict) -> dict:
    works = {work["id"]: work for work in snapshot["works"]}
    return {
        "id": candidate.id, "exploration_id": candidate.exploration_id,
        "version_id": candidate.version_id, "gap_id": candidate.gap_id,
        "title": candidate.title, "gap": candidate.gap_text, "domain": candidate.domain_tag,
        "theme": candidate.theme, "status": candidate.status, "added_at": candidate.added_at,
        "papers": [works[i] for i in candidate.source_work_ids if i in works],
    }


async def _exploration_out(session: AsyncSession, row: Exploration) -> dict:
    version = await session.get(ExplorationVersion, row.current_version_id)
    return {
        "id": row.id, "title": row.title or version.snapshot["hub"][:120],
        "terms": row.seed_terms, "saved_at": row.saved_at, "version_id": version.id,
        "map": version.snapshot, "candidates": await _candidates(session, row.id),
    }


async def store_map(db: Database, user_id: uuid.UUID, exploration_id: uuid.UUID | None,
                    snapshot: dict, pool_hash: str, model: str, prompt_version: str) -> dict:
    """Keep a finished map as a draft, or as the next version of an exploration."""
    async with db.sessions.begin() as session:
        if exploration_id is None:
            row = Exploration(user_id=user_id, seed_terms=snapshot["terms"])
            session.add(row)
            await session.flush()
        else:
            row = await _owned(session, user_id, exploration_id)
        last = await session.scalar(
            select(func.max(ExplorationVersion.version_no))
            .where(ExplorationVersion.exploration_id == row.id))
        version = ExplorationVersion(
            exploration_id=row.id, version_no=(last or 0) + 1, snapshot=snapshot,
            pool_hash=pool_hash, model_version=model, prompt_version=prompt_version)
        session.add(version)
        await session.flush()
        row.current_version_id, row.seed_terms = version.id, snapshot["terms"]
        row.updated_at = now()
        return {"exploration_id": str(row.id), "version_id": str(version.id)}


async def seed_terms(db: Database, user_id: uuid.UUID, exploration_id: uuid.UUID) -> list[str]:
    async with db.sessions() as session:
        return (await _owned(session, user_id, exploration_id)).seed_terms


async def list_saved(db: Database, user_id: uuid.UUID) -> list[dict]:
    async with db.sessions() as session:
        rows = await session.scalars(
            select(Exploration)
            .where(Exploration.user_id == user_id, Exploration.saved_at.is_not(None))
            .order_by(Exploration.saved_at.desc()))
        return [await _exploration_out(session, row) for row in rows.all()]


async def get_exploration(db: Database, user_id: uuid.UUID, exploration_id: uuid.UUID) -> dict:
    async with db.sessions() as session:
        return await _exploration_out(session, await _owned(session, user_id, exploration_id))


async def change_exploration(db: Database, user_id: uuid.UUID, exploration_id: uuid.UUID,
                             title: str | None = None, save: bool = False) -> dict:
    async with db.sessions.begin() as session:
        row = await _owned(session, user_id, exploration_id)
        if title and title.strip():
            row.title = title.strip()
        if save and row.saved_at is None:
            row.saved_at = now()
        row.updated_at = now()
        await session.flush()
        return await _exploration_out(session, row)


async def delete_exploration(db: Database, user_id: uuid.UUID,
                             exploration_id: uuid.UUID) -> None:
    async with db.sessions.begin() as session:
        await _owned(session, user_id, exploration_id)
        # Versions go with it (cascade). Candidates are removed first, because on SQL Server
        # their link to the exploration does not cascade.
        await session.execute(delete(Candidate).where(Candidate.exploration_id == exploration_id))
        await session.execute(delete(Exploration).where(Exploration.id == exploration_id))


async def add_candidate(db: Database, user_id: uuid.UUID, exploration_id: uuid.UUID,
                        version_id: uuid.UUID, gap_id: str) -> dict:
    """Shortlist a gap. Its text is copied from the stored map, never taken from the caller."""
    async with db.sessions.begin() as session:
        await _owned(session, user_id, exploration_id)
        version = await session.get(ExplorationVersion, version_id)
        if version is None or version.exploration_id != exploration_id:
            raise NotFound("No such map version.")
        cluster = next((c for c in version.snapshot["clusters"]
                        if c["gap"] and c["gap"]["id"] == gap_id), None)
        if cluster is None:
            raise NotFound("No such gap in this map.")
        row = await session.scalar(select(Candidate).where(
            Candidate.version_id == version_id, Candidate.gap_id == gap_id))
        if row is None:
            gap = cluster["gap"]
            row = Candidate(
                exploration_id=exploration_id, version_id=version_id, user_id=user_id,
                gap_id=gap_id, title=gap["title"], gap_text=gap["text"],
                domain_tag=gap["domain"][:200], theme=cluster["label"],
                source_work_ids=gap["work_ids"])
            session.add(row)
            await session.flush()
        return _candidate_out(row, version.snapshot)


async def set_status(db: Database, user_id: uuid.UUID, candidate_id: uuid.UUID,
                     status: str) -> dict:
    async with db.sessions.begin() as session:
        row = await _candidate(session, user_id, candidate_id)
        if status == "lead":  # one lead per exploration
            await session.execute(update(Candidate).where(
                Candidate.exploration_id == row.exploration_id).values(status="saved"))
        row.status = status
        await session.flush()
        version = await session.get(ExplorationVersion, row.version_id)
        return _candidate_out(row, version.snapshot)


async def remove_candidate(db: Database, user_id: uuid.UUID, candidate_id: uuid.UUID) -> None:
    async with db.sessions.begin() as session:
        row = await _candidate(session, user_id, candidate_id)
        await session.delete(row)
