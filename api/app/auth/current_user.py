"""Who is asking.

There is no sign-in yet: every request is the same local developer, so the API must not
be reachable by others. Entra token checks replace this function.
"""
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


async def current_user(request: Request) -> uuid.UUID:
    db = await database(request)
    return await db.user_id(LOCAL_SUBJECT)


UserId = Annotated[uuid.UUID, Depends(current_user)]
