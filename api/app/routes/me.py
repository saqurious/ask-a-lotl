"""Who is signed in, and for the owner, who else has a place."""
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.auth.current_user import Place, UserId, database, signed_in_name
from app.db.engine import REMOVED

router = APIRouter(prefix="/v1", tags=["sign-in"])


class Person(BaseModel):
    id: uuid.UUID
    name: str
    allowed: bool  # false: the owner removed them


class Me(BaseModel):
    name: str | None = None  # empty when there is no sign-in, as on a developer's machine
    has_place: bool = True
    places: int = 0
    people: list[Person] | None = None  # the others, for the owner only


class Change(BaseModel):
    allowed: bool


@router.get("/me", summary="Who is signed in")
async def me(request: Request, found: Place) -> Me:
    settings = request.app.state.settings
    if settings.auth_mode == "none":
        return Me()
    answer = Me(name=signed_in_name(request), has_place=found is not None,
                places=settings.max_users)
    if found is not None:
        everyone = await (await database(request)).people()
        if everyone[0].id == found:
            answer.people = [
                Person(id=user.id, name=user.email or "Unnamed account",
                       allowed=not user.external_subject.startswith(REMOVED))
                for user in everyone[1:]]
    return answer


@router.patch("/people/{person_id}", status_code=204,
              summary="Remove someone, or let them back in (owner only)")
async def change_person(person_id: uuid.UUID, body: Change, request: Request,
                        user_id: UserId) -> None:
    settings = request.app.state.settings
    db = await database(request)
    everyone = await db.people()
    if settings.auth_mode == "none" or not everyone or everyone[0].id != user_id:
        raise HTTPException(403, "Only the owner of this app can do that.")
    if person_id not in [user.id for user in everyone[1:]]:
        raise HTTPException(404, "No such person.")
    if not await db.set_allowed(person_id, body.allowed, settings.max_users):
        raise HTTPException(409, "No place is free. Remove someone else first.")
