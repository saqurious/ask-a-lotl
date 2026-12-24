"""Who is asking.

AUTH_MODE=none (this machine): every request is the same local developer, so the API must
not be reachable by others.

AUTH_MODE=appservice (Azure): App Service signs people in with Microsoft or Google, and names
them in headers that callers cannot set themselves. The headers are believed only while App
Service says sign-in is on, so switching it off closes the API instead of opening it. With
Google on, requests from people who have not signed in reach the app, so every route that
needs a person must ask for one here.

Any Microsoft or Google account can sign in, so who may use the app is decided here: the first
MAX_USERS accounts get a place. The first of them is the owner, who can remove the others and
change the settings.
"""
import os
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.db.engine import Database

LOCAL_SUBJECT = "local-developer"
# App Service's name for each provider, and how the stored name of its people starts.
PROVIDERS = {"aad": "entra", "google": "google"}
NO_PLACE = ("All places in this app are taken, or yours was removed. "
            "Ask the person who shared the link.")
DATABASE_DOWN = "The database could not be opened. Try again in a minute; the API log has the reason."


async def database(request: Request) -> Database:
    db = await request.app.state.databases.get()
    if db is None:
        raise HTTPException(503, DATABASE_DOWN)
    return db


def signed_in(request: Request) -> str:
    """The stored name for this person. Refuses anyone who is not signed in."""
    if request.app.state.settings.auth_mode == "none":
        return LOCAL_SUBJECT
    if os.environ.get("WEBSITE_AUTH_ENABLED", "").lower() != "true":
        raise HTTPException(503, "Sign-in is switched off on this server, so the API is closed.")
    person = request.headers.get("x-ms-client-principal-id", "")
    provider = PROVIDERS.get(request.headers.get("x-ms-client-principal-idp", ""))
    if not person or not provider:
        raise HTTPException(401, "Sign in to use the app.")
    return f"{provider}:{person}"


Subject = Annotated[str, Depends(signed_in)]  # checked before the database is touched


def signed_in_name(request: Request) -> str:
    return (request.headers.get("x-ms-client-principal-name") or "Signed in")[:320]


async def place(request: Request, subject: Subject) -> uuid.UUID | None:
    """This person's row, taking a free place on their first visit. None: they have none."""
    db = await database(request)
    if subject == LOCAL_SUBJECT:
        return await db.user_id(subject)
    settings = await request.app.state.runtime.settings(db)
    return await db.user_id(subject, signed_in_name(request), settings.max_users)


Place = Annotated[uuid.UUID | None, Depends(place)]


async def current_user(found: Place) -> uuid.UUID:
    if found is None:
        raise HTTPException(403, NO_PLACE)
    return found


UserId = Annotated[uuid.UUID, Depends(current_user)]


async def owner(request: Request, user_id: UserId) -> uuid.UUID:
    """The first person who signed in. Without sign-in, the local developer."""
    if request.app.state.settings.auth_mode != "none":
        everyone = await (await database(request)).people()
        if not everyone or everyone[0].id != user_id:
            raise HTTPException(403, "Only the owner of this app can do that.")
    return user_id


Owner = Annotated[uuid.UUID, Depends(owner)]
