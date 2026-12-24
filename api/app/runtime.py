"""Settings the owner changes while the app runs.

The .env file on this machine, and the app settings on Azure, give the defaults. What the owner
saves on the Admin page is kept in the database and takes their place, without a restart. A new
API key goes to Key Vault on Azure, and to the local database on this machine.
"""
import asyncio
import json
import logging
import os
import time
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from app.clients.keyvault import KeyVault
from app.clients.llm import LLMClient
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import Settings
from app.db import saved_settings
from app.db.engine import Database

# The key settings and their names in Key Vault.
KEYS = {"llm_api_key": "llm-api-key", "openalex_api_key": "openalex-api-key"}
# Saved values are read again after this long, in case more than one copy of the app runs.
REREAD_SECONDS = 60
log = logging.getLogger(__name__)


class Values(BaseModel):
    """The settings the Admin page may change, apart from the keys, and their limits.

    Where explorations are stored and how people sign in are not here: a wrong value there
    would lock everyone out, or let everyone in.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    llm_base_url: str | None = Field(None, max_length=300)
    llm_model: str | None = Field(None, min_length=1, max_length=100)
    llm_reasoning_effort: Literal[
        "", "none", "minimal", "low", "medium", "high", "xhigh"] | None = None
    llm_context_tokens: int | None = Field(None, ge=4000, le=1_000_000)
    llm_max_parallel: int | None = Field(None, ge=1, le=16)
    llm_input_usd_per_mtok: float | None = Field(None, ge=0, le=1000)
    llm_output_usd_per_mtok: float | None = Field(None, ge=0, le=1000)
    daily_spend_cap_usd: float | None = Field(None, ge=0, le=100)
    retrieval_min_year: int | None = Field(None, ge=0, le=2100)
    max_users: int | None = Field(None, ge=1, le=10)


NAMES = tuple(Values.model_fields)


class Invalid(ValueError):
    """A change that is refused. The message is shown to the owner."""


class Runtime:
    """The settings in force now, and the clients built from them."""

    def __init__(self, base: Settings, openalex: OpenAlexClient | None = None, model=None,
                 vault: KeyVault | None = None):
        self.base = base
        self.vault = vault
        if vault is None and base.key_vault_url:
            self.vault = KeyVault(base.key_vault_url)
        self.new_openalex = OpenAlexClient  # tests replace it
        self._openalex, self._model = openalex, model  # given by tests
        self._rows: dict | None = None
        self._read_at = 0.0
        self._vault_keys: dict[str, tuple] = {}  # name: (when saved, key)
        self._built: dict[tuple, object] = {}
        self._saving = asyncio.Lock()

    @property
    def deployed(self) -> bool:
        return self.base.auth_mode == "appservice" or "WEBSITE_SITE_NAME" in os.environ

    @property
    def keys_editable(self) -> bool:
        """On Azure a key goes to Key Vault or nowhere, never into the database."""
        return self.vault is not None or not self.deployed

    async def _saved(self, db: Database) -> dict:
        if self._rows is None or time.monotonic() - self._read_at > REREAD_SECONDS:
            self._rows = await saved_settings.load(db)
            self._read_at = time.monotonic()
        return self._rows

    def _apply(self, rows: dict) -> Settings:
        changes = {}
        for name in NAMES:
            if name in rows:
                try:
                    value = json.loads(rows[name][0])
                    changes[name] = getattr(Values.model_validate({name: value}), name)
                except ValueError:
                    log.warning("the saved value of %s is not valid, so it is not used", name)
        return self.base.model_copy(update=changes)

    async def settings(self, db: Database) -> Settings:
        return self._apply(await self._saved(db))

    async def _key(self, rows: dict, name: str) -> str:
        if name not in rows or not self.keys_editable:
            return getattr(self.base, name)
        value, saved_at = rows[name]
        if self.vault is None:
            return value
        if self._vault_keys.get(name, (None,))[0] != saved_at:
            self._vault_keys[name] = (saved_at, await self.vault.get(KEYS[name]))
        return self._vault_keys[name][1]

    async def clients(self, db: Database) -> tuple[Settings, OpenAlexClient, object]:
        """What one exploration needs. Clients are kept for as long as their settings last."""
        rows = await self._saved(db)
        current = self._apply(rows)
        openalex, model = self._openalex, self._model
        if openalex is None:
            key = await self._key(rows, "openalex_api_key")
            openalex = self._keep(("openalex", key),
                                  lambda: self.new_openalex(key, current.openalex_base_url))
        if model is None:
            args = (current.llm_base_url, await self._key(rows, "llm_api_key"),
                    current.llm_model, current.llm_reasoning_effort)
            model = self._keep(("llm", *args), lambda: LLMClient(*args))
        return current, openalex, model

    def _keep(self, key: tuple, make):
        # Old clients stay open until shutdown, because a running exploration may use one.
        if key not in self._built:
            self._built[key] = make()
        return self._built[key]

    async def describe(self, db: Database) -> dict:
        """For the Admin page. Says whether each key is set, never what it is."""
        rows = await saved_settings.load(db)
        current = self._apply(rows)
        return {
            "values": {name: getattr(current, name) for name in NAMES},
            "defaults": {name: getattr(self.base, name) for name in NAMES},
            "changed": sorted(name for name in rows if name in NAMES or name in KEYS),
            "keys": {name: bool(name in rows or getattr(self.base, name)) for name in KEYS},
            "keys_editable": self.keys_editable,
            "keys_resettable": self.vault is None and self.keys_editable,
        }

    async def save(self, db: Database, values: Values, keys: dict[str, str],
                   reset: list[str]) -> list[str]:
        """Check the whole change, then make it. Returns the names that were given."""
        async with self._saving:
            rows = await saved_settings.load(db)
            new = values.model_dump(exclude_none=True)
            self._check(rows, new, keys, reset)
            if "openalex_api_key" in keys:
                await self._try_openalex(keys["openalex_api_key"])
            put, remove = {}, list(reset)
            for name, value in new.items():
                if value == getattr(self.base, name):
                    remove.append(name)  # the default again
                else:
                    put[name] = json.dumps(value)
            # The model key goes last: if another write fails, it is not left in Key Vault for
            # an address it does not belong to.
            for name, key in sorted(keys.items(), reverse=True):
                if self.vault is None:
                    put[name] = key
                else:
                    await self.vault.set(KEYS[name], key)
                    put[name] = ""  # only records that the key is now read from Key Vault
            await saved_settings.write(db, put, remove)
            self._rows = None
            return sorted({*new, *keys, *reset})

    def _check(self, rows: dict, new: dict, keys: dict[str, str], reset: list[str]) -> None:
        unknown = [name for name in reset if name not in NAMES and name not in KEYS]
        if unknown:
            raise Invalid(f"There is no setting called {unknown[0]}.")
        if set(reset) & {*new, *keys}:
            raise Invalid("A setting cannot be changed and reset at once.")
        if keys and not self.keys_editable:
            raise Invalid("Keys cannot be changed here until a full deployment has connected "
                          "the app to Key Vault.")
        for key in keys.values():
            if not 1 <= len(key) <= 512 or not key.isprintable() or " " in key:
                raise Invalid("That does not look like a key. Paste it again, without spaces.")
        if self.vault is not None and set(reset) & set(KEYS):
            raise Invalid("A key kept in Key Vault has no default to go back to. Enter the key.")

        if "llm_base_url" in new:
            self._check_address(new["llm_base_url"])
        before = self._apply(rows).llm_base_url
        after = new.get("llm_base_url",
                        self.base.llm_base_url if "llm_base_url" in reset else before)
        # A key goes to whatever the address is, so one is never carried over to a new address.
        default_pair = "llm_api_key" in reset and after == self.base.llm_base_url
        if after != before and "llm_api_key" not in keys and not default_pair:
            raise Invalid("A new model address needs the key for it. Enter both together.")
        if "llm_api_key" in reset and after != self.base.llm_base_url:
            raise Invalid("The default key is used with the default address only. Reset both.")

    def _check_address(self, address: str) -> None:
        try:
            parts = urlsplit(address)
            _ = parts.port  # raises on a port that is not a number
        except ValueError:
            raise Invalid("The model address is not a web address.") from None
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise Invalid("The model address must start with https:// or http://.")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise Invalid("The model address cannot hold a user name, password or query.")
        if self.deployed and parts.scheme != "https":
            raise Invalid("On Azure the model address must start with https://.")

    async def _try_openalex(self, key: str) -> None:
        """A wrong key would stop every search, so it is tried before it is kept."""
        client = self.new_openalex(key, self.base.openalex_base_url, retries=0)
        try:
            await client.search_works({}, per_page=1)
        except OpenAlexError:
            raise Invalid("OpenAlex did not accept that key, so nothing was changed.") from None
        finally:
            await client.__aexit__(None, None, None)

    async def close(self) -> None:
        for client in self._built.values():
            await client.__aexit__(None, None, None)
        if self.vault:
            await self.vault.close()
