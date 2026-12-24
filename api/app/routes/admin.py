"""The Admin page's API: the owner reads and changes the settings."""
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, SecretStr

from app.auth.current_user import Owner, database
from app.clients.alerts import AlertError
from app.clients.keyvault import KeyVaultError
from app.runtime import Invalid, Values

router = APIRouter(prefix="/v1/admin", tags=["admin"])
log = logging.getLogger(__name__)


class AdminSettings(BaseModel):
    values: dict[str, str | int | float]  # in force now
    defaults: dict[str, str | int | float]  # from .env, or the app settings on Azure
    changed: list[str]  # saved here, so they replace the default
    keys: dict[str, bool]  # whether each key is set; a key is never sent back
    keys_editable: bool
    keys_resettable: bool  # false with Key Vault, which holds no default to go back to


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: Values = Values()
    keys: dict[Literal["llm_api_key", "openalex_api_key"], SecretStr] = {}
    reset: list[str] = []  # go back to the default


@router.get("/settings", summary="Read the settings (owner only)")
async def read_settings(request: Request, user_id: Owner) -> AdminSettings:
    return await request.app.state.runtime.describe(await database(request))


@router.patch("/settings", summary="Change the settings (owner only)")
async def change_settings(body: Change, request: Request, user_id: Owner) -> AdminSettings:
    runtime = request.app.state.runtime
    db = await database(request)
    keys = {name: value.get_secret_value().strip() for name, value in body.keys.items()}
    try:
        changed = await runtime.save(db, body.values, keys, body.reset)
    except Invalid as err:
        raise HTTPException(422, str(err)) from None
    except KeyVaultError as err:
        log.error("could not save a key: %s", err)
        raise HTTPException(
            502, f"{err} The settings were not saved, so save again with the keys. Just after "
                 "a deployment, permission can take a few minutes to start working.") from None
    log.info("settings changed by the owner: %s", ", ".join(changed))  # names, never values
    return await runtime.describe(db)


class Alerts(BaseModel):
    available: bool  # false where there is no alert rule, as on a developer's machine
    paused: bool = False


class Pause(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paused: bool


def _alert_failure(err: AlertError) -> HTTPException:
    log.error("could not use the alert rule: %s", err)
    return HTTPException(502, f"{err} Just after a deployment, permission can take a few "
                              "minutes to start working.")


@router.get("/alerts", summary="Are the email alerts paused? (owner only)")
async def read_alerts(request: Request, user_id: Owner) -> Alerts:
    rule = request.app.state.alerts
    if rule is None:
        return Alerts(available=False)
    try:
        return Alerts(available=True, paused=await rule.paused())
    except AlertError as err:
        raise _alert_failure(err) from None


@router.patch("/alerts", summary="Pause or resume the email alerts (owner only)")
async def change_alerts(body: Pause, request: Request, user_id: Owner) -> Alerts:
    rule = request.app.state.alerts
    if rule is None:
        raise HTTPException(409, "There are no alerts to pause here. They run on Azure, "
                                 "after a full deployment.")
    try:
        await rule.set_paused(body.paused)
    except AlertError as err:
        raise _alert_failure(err) from None
    log.info("alerts %s by the owner", "paused" if body.paused else "resumed")
    return Alerts(available=True, paused=body.paused)
