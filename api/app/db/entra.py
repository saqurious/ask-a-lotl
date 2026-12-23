"""Sign in to PostgreSQL with the app's managed identity, so there is no password to keep."""
import asyncio
from collections.abc import Awaitable, Callable

SCOPE = "https://ossrdbms-aad.database.windows.net/.default"


def password_source(credential=None) -> Callable[[], Awaitable[str]]:
    """What the driver calls for each new connection. The credential caches its token."""
    if credential is None:
        from azure.identity import ManagedIdentityCredential

        credential = ManagedIdentityCredential()

    async def password() -> str:
        return (await asyncio.to_thread(credential.get_token, SCOPE)).token

    return password
