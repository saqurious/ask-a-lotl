"""Application settings, read from environment variables or the root .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore"
    )

    openalex_api_key: str = ""
    openalex_base_url: str = "https://api.openalex.org"
    retrieval_cache_dir: Path = REPO_ROOT / ".cache" / "retrieval"


@lru_cache
def get_settings() -> Settings:
    return Settings()
