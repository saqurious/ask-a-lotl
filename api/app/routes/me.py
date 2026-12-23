"""Who is signed in, for the web app. Does not touch the database."""
from fastapi import APIRouter, Request

from app.auth.current_user import Subject

router = APIRouter(prefix="/v1", tags=["sign-in"])


@router.get("/me", summary="Who is signed in")
async def me(request: Request, subject: Subject) -> dict[str, str | None]:
    """`name` is empty when there is no sign-in, as on a developer's machine."""
    if request.app.state.settings.auth_mode == "none":
        return {"name": None}
    return {"name": request.headers.get("x-ms-client-principal-name") or "Signed in"}
