"""Who is asking.

AUTH_MODE=none (this machine): every request is the same local developer, so the API must
not be reachable by others.

AUTH_MODE=appservice (Azure): App Service signs people in with Microsoft Entra before a
request arrives, and names them in headers that callers cannot set themselves. Who may sign
in is decided in Entra (scripts/deploy.ps1). The headers are believed only while App Service
says sign-in is on, so switching it off closes the API instead of opening it.
"""
import os
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.db.engine import Database

LOCAL_SUBJECT = "local-developer"


async def database(request: Request) -> Database:
    db = await request.app.state.databases.get()
    if db is None:
        raise HTTPException(503, "The database could not be opened. The API log has the reason.")
    return db


def signed_in(request: Request) -> str:
    """The stored name for this person. Refuses anyone who is not signed in."""
    if request.app.state.settings.auth_mode == "none":
        return LOCAL_SUBJECT
    if os.environ.get("WEBSITE_AUTH_ENABLED", "").lower() != "true":
        raise HTTPException(503, "Sign-in is switched off on this server, so the API is closed.")
    person = request.headers.get("x-ms-client-principal-id", "")
    if not person or request.headers.get("x-ms-client-principal-idp", "") != "aad":
        raise HTTPException(401, "Sign in with your Microsoft account.")
    return f"entra:{person}"


Subject = Annotated[str, Depends(signed_in)]  # checked before the database is touched


async def current_user(request: Request, subject: Subject) -> uuid.UUID:
    db = await database(request)
    return await db.user_id(subject)


UserId = Annotated[uuid.UUID, Depends(current_user)]
