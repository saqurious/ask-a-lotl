"""A failure behind the API still gets an answer that says what happened."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import InterfaceError, OperationalError, ProgrammingError
from test_api import FakeModel, fake_openalex

from app.config import Settings
from app.db.engine import Database
from app.main import create_app


@pytest.fixture
def api(tmp_path):
    settings = Settings(_env_file=None, retrieval_cache_dir=tmp_path, openalex_api_key="",
                        llm_model="",
                        database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db")
    app = create_app(settings, fake_openalex(), FakeModel())
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def fail_with(monkeypatch, error: Exception) -> None:
    async def user_id(*args, **kwargs):
        raise error

    monkeypatch.setattr(Database, "user_id", user_id)


@pytest.mark.parametrize("kind", [InterfaceError, OperationalError, ProgrammingError])
def test_database_lost_after_start_up(api, monkeypatch, caplog, kind):
    fail_with(monkeypatch, kind("SELECT 1", None, Exception("Login failed for user")))
    reply = api.get("/v1/me")
    assert reply.status_code == 503
    assert reply.headers["content-type"] == "application/problem+json"
    assert reply.json()["detail"].startswith("The database could not be opened.")
    assert "Login failed" not in reply.text  # the reason is for the log only
    assert "Login failed" in caplog.text


def test_any_other_failure_is_said_too(api, monkeypatch):
    fail_with(monkeypatch, RuntimeError("secret detail"))
    reply = api.get("/v1/me")
    assert reply.status_code == 500
    assert reply.headers["content-type"] == "application/problem+json"
    assert "secret detail" not in reply.text
