"""Pause and resume the app's alert rule in Azure Monitor, for the Admin page.

The app's managed identity may change that one rule (infra/modules/alert-pause.bicep).
The rule itself records whether it is paused, so nothing is kept in the app.
"""
import asyncio

import httpx

SCOPE = "https://management.azure.com/.default"
API_VERSION = "2023-12-01"


class AlertError(Exception):
    """Azure Monitor could not be used."""


def _code(response: httpx.Response) -> str:
    """Azure's name for the error, such as AuthorizationFailed."""
    try:
        return f", {response.json()['error']['code']}"
    except (ValueError, KeyError, TypeError):
        return ""


class AlertRule:
    def __init__(self, resource_id: str, credential=None,
                 transport: httpx.AsyncBaseTransport | None = None):
        if credential is None:
            from azure.identity import ManagedIdentityCredential

            credential = ManagedIdentityCredential()
        self._credential = credential
        self._path = "/" + resource_id.strip("/")
        self._http = httpx.AsyncClient(base_url="https://management.azure.com", timeout=30,
                                       transport=transport)

    async def paused(self) -> bool:
        rule = (await self._call("GET")).json()
        return not rule["properties"]["enabled"]

    async def set_paused(self, paused: bool) -> None:
        await self._call("PATCH", {"properties": {"enabled": not paused}})

    async def _call(self, method: str, body: dict | None = None) -> httpx.Response:
        try:
            token = await asyncio.to_thread(self._credential.get_token, SCOPE)
            response = await self._http.request(
                method, self._path, params={"api-version": API_VERSION}, json=body,
                headers={"Authorization": f"Bearer {token.token}"})
        except Exception as err:
            raise AlertError(f"Azure Monitor could not be reached ({type(err).__name__}).") from err
        if response.status_code != 200:
            raise AlertError("Azure Monitor refused the request "
                             f"(HTTP {response.status_code}{_code(response)}).")
        return response

    async def close(self) -> None:
        await self._http.aclose()
