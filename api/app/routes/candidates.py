"""The shortlist."""
import uuid

from fastapi import APIRouter, Request

from app.auth.current_user import UserId, database
from app.db import repository
from app.schemas.api import CandidateOut, CandidateRequest, StatusChange

router = APIRouter(prefix="/v1", tags=["candidates"])


@router.post("/explorations/{exploration_id}/candidates", summary="Add a gap to the shortlist")
async def add_candidate(exploration_id: uuid.UUID, body: CandidateRequest, request: Request,
                        user_id: UserId) -> CandidateOut:
    return await repository.add_candidate(
        await database(request), user_id, exploration_id, body.version_id, body.gap_id)


@router.patch("/candidates/{candidate_id}", summary="Set saved or lead")
async def set_status(candidate_id: uuid.UUID, body: StatusChange, request: Request,
                     user_id: UserId) -> CandidateOut:
    return await repository.set_status(await database(request), user_id, candidate_id, body.status)


@router.delete("/candidates/{candidate_id}", status_code=204, summary="Remove")
async def remove_candidate(candidate_id: uuid.UUID, request: Request,
                           user_id: UserId) -> None:
    await repository.remove_candidate(await database(request), user_id, candidate_id)
