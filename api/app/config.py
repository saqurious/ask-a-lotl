"""Application settings, read from environment variables or the root .env file."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore"
    )

    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "local"
    llm_model: str = ""
    llm_reasoning_effort: str = ""  # reasoning models only, for example "none"; empty: not sent
    llm_context_tokens: int = 16384
    llm_max_parallel: int = 4  # use 1 for a local server that queues requests

    applicationinsights_connection_string: str = ""  # empty: no telemetry

    retrieval_min_year: int = 0  # for example 2024; 0 means no date limit

    # A file on this machine. Azure uses PostgreSQL: postgresql+asyncpg://...
    database_url: str = f"sqlite+aiosqlite:///{(REPO_ROOT / '.cache' / 'lotl.db').as_posix()}"
    # "entra": sign in to PostgreSQL with the app's Azure identity instead of a password.
    database_auth: Literal["url", "entra"] = "url"

    # "appservice": only people App Service has signed in; "none": no sign-in, one local user.
    auth_mode: Literal["none", "appservice"] = "none"
    # With sign-in, the first accounts to sign in get a place, up to this many.
    max_users: int = 3

    # No new model calls once a day's cost (UTC) reaches the cap. 0 stops them all.
    daily_spend_cap_usd: float = 10.0
    llm_input_usd_per_mtok: float = 0.10  # gpt-6-luna list price; change with the model
    llm_output_usd_per_mtok: float = 0.50  # both 0 for a local model: nothing to cap

    # Where the Admin page keeps a new API key on Azure, for example
    # https://my-vault.vault.azure.net. Empty on this machine.
    key_vault_url: str = ""

    # The resource ID of the Azure Monitor alert rule, which the Admin page can pause.
    alert_rule_id: str = ""

    openalex_api_key: str = ""
    openalex_base_url: str = "https://api.openalex.org"
    retrieval_cache_dir: Path = REPO_ROOT / ".cache" / "retrieval"

    # The built web app, served by the API if the folder exists. scripts/package_api.py puts it
    # there for Azure; on this machine Vite serves the web app and the folder is absent.
    web_dir: Path = Path(__file__).resolve().parents[1] / "web"  # beside app/, here and on Azure


@lru_cache
def get_settings() -> Settings:
    return Settings()
