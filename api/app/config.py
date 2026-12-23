"""Application settings, read from environment variables or the root .env file."""
from functools import lru_cache
from pathlib import Path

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

    retrieval_min_year: int = 0  # for example 2024; 0 means no date limit

    openalex_api_key: str = ""
    openalex_base_url: str = "https://api.openalex.org"
    retrieval_cache_dir: Path = REPO_ROOT / ".cache" / "retrieval"


@lru_cache
def get_settings() -> Settings:
    return Settings()
