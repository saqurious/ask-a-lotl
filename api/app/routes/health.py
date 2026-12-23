"""Health probe for App Service and monitoring."""
from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/healthz", summary="Is the service running?")
async def healthz() -> dict[str, str]:
    """Checks the process only. It does not call OpenAlex or the model, which cost money."""
    return {"status": "ok"}
