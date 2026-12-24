"""Read and write the two API keys in Azure Key Vault with the app's managed identity.

Used by the Admin page. The app's identity may write those two secrets only
(infra/modules/secret-write.bicep).
"""
import asyncio

import httpx

SCOPE = "https://vault.azure.net/.default"
API_VERSION = "7.4"


class KeyVaultError(Exception):
    """Key Vault could not be used. The message never holds a secret."""


class KeyVault:
    def __init__(self, url: str, credential=None,
                 transport: httpx.AsyncBaseTransport | None = None):
        if credential is None:
            from azure.identity import ManagedIdentityCredential

            credential = ManagedIdentityCredential()
        self._credential = credential
        self._http = httpx.AsyncClient(base_url=url.rstrip("/"), timeout=30, transport=transport)

    async def get(self, name: str) -> str:
        return (await self._call("GET", name)).json()["value"]

    async def set(self, name: str, value: str) -> None:
        await self._call("PUT", name, {"value": value})

    async def _call(self, method: str, name: str, body: dict | None = None) -> httpx.Response:
        try:
            token = await asyncio.to_thread(self._credential.get_token, SCOPE)
            response = await self._http.request(
                method, f"/secrets/{name}", params={"api-version": API_VERSION}, json=body,
                headers={"Authorization": f"Bearer {token.token}"})
        except Exception as err:
            raise KeyVaultError(f"Key Vault could not be reached ({type(err).__name__}).") from err
        if response.status_code != 200:
            raise KeyVaultError(f"Key Vault refused the request for {name} "
                                f"(HTTP {response.status_code}).")
        return response

    async def close(self) -> None:
        await self._http.aclose()
