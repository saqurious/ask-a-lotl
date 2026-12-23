"""What Azure SQL needs that the other databases do not. No server is used here."""
import asyncio
import importlib.util
import io
import re
import struct
from types import SimpleNamespace

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db import azure_sql
from app.db.engine import MIGRATIONS
from app.main import create_app

URL = make_url("mssql+aioodbc://sql-x.database.windows.net:1433/lotl"
               "?driver=ODBC+Driver+18+for+SQL+Server")


class Token:
    token = "from-azure"


class Credential:
    def __init__(self):
        self.asked = []

    def get_token(self, scope):
        self.asked.append(scope)
        return Token()


class Server:
    """Stands in for the driver: fails with each error in turn, then connects."""

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), []

    async def connect(self, **options):
        self.calls.append(options)
        if self.errors:
            raise RuntimeError(self.errors.pop(0))
        return "connection"


@pytest.fixture
def no_waiting(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(azure_sql.asyncio, "sleep", sleep)
    return waits


def test_signs_in_with_a_token_and_never_a_password():
    server, credential = Server(), Credential()
    connect = azure_sql.creator(URL, "entra", credential, server.connect)
    assert asyncio.run(connect()) == "connection"
    assert credential.asked == [azure_sql.SCOPE]
    [call] = server.calls
    assert call["dsn"] == ("Driver={ODBC Driver 18 for SQL Server};"
                           "Server=tcp:sql-x.database.windows.net,1433;Database={lotl};"
                           "Encrypt=yes;TrustServerCertificate=no")
    attribute = call["attrs_before"][1256]
    assert struct.unpack("<I", attribute[:4])[0] == len(attribute) - 4
    assert attribute[4:].decode("utf-16-le") == "from-azure"


def test_a_password_in_the_url_cannot_break_the_connection_string():
    url = make_url("mssql+aioodbc://sa:a%3Bb%7Dc@localhost/lotl")
    assert azure_sql.connection_string(url, "url").endswith("UID={sa};PWD={a;b}}c}")


def test_waits_for_a_paused_database(no_waiting):
    asleep = "[42000] Database 'lotl' is not currently available. (40613)"
    server = Server(asleep, asleep)
    connect = azure_sql.creator(URL, "entra", Credential(), server.connect)
    assert asyncio.run(connect()) == "connection"
    assert len(server.calls) == 3 and no_waiting == [5, 5]


def test_other_errors_are_not_retried(no_waiting):
    server = Server("[28000] Login failed for user '<token-identified principal>'. (18456)")
    connect = azure_sql.creator(URL, "entra", Credential(), server.connect)
    with pytest.raises(RuntimeError, match="18456"):
        asyncio.run(connect())
    assert len(server.calls) == 1 and no_waiting == []


def test_gives_up_on_a_database_that_stays_away(no_waiting, monkeypatch):
    clock = iter(range(0, 1000, 30))  # each look at the clock is 30 seconds later
    monkeypatch.setattr(azure_sql, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    server = Server(*["(40613)"] * 20)
    connect = azure_sql.creator(URL, "entra", Credential(), server.connect)
    with pytest.raises(RuntimeError, match="40613"):
        asyncio.run(connect())
    assert len(server.calls) == 4


def test_no_connection_is_kept_open(monkeypatch):
    """An open connection would stop the free database from ever pausing."""
    from app.db import engine as module

    made = {}

    def create(url, **options):
        made.update(options)
        raise RuntimeError("stop here")

    monkeypatch.setattr(module, "create_async_engine", create)
    monkeypatch.setattr(module.azure_sql, "creator", lambda url, auth: "creator")
    with pytest.raises(RuntimeError):
        asyncio.run(module.Database.open(str(URL), "entra"))
    assert made["poolclass"] is NullPool and made["async_creator"] == "creator"


def test_the_app_does_not_wake_azure_sql_when_it_starts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import engine as module

    opened = []

    async def open_(url, auth="url"):
        opened.append(url)
        raise RuntimeError("asleep")

    monkeypatch.setattr(module.Database, "open", open_)
    settings = Settings(_env_file=None, retrieval_cache_dir=tmp_path, openalex_api_key="",
                        llm_model="", database_url=str(URL), database_auth="entra")
    with TestClient(create_app(settings, object(), object())) as client:
        assert client.get("/healthz").status_code == 200 and opened == []
        assert client.get("/v1/explorations").status_code == 503 and len(opened) == 1


def _sql_server_script() -> str:
    """The first migration as SQL Server would receive it."""
    path = MIGRATIONS / "versions" / "0001_accounts_explorations_spend.py"
    spec = importlib.util.spec_from_file_location("migration_0001", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    out = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="mssql", opts={"as_sql": True, "output_buffer": out})
    with Operations.context(context):
        migration.upgrade()
    return out.getvalue()


def test_sql_server_gets_unicode_text():
    script = _sql_server_script()
    assert "NVARCHAR(max)" in script
    assert re.findall(r"(?<!N)VARCHAR", script) == []


def test_sql_server_gets_one_cascade_route_to_each_table():
    """SQL Server rejects a table that a delete could reach by two routes (error 1785)."""
    children: dict[str, list[str]] = {}
    for table, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", _sql_server_script(),
                                  re.DOTALL):
        for parent in re.findall(r"REFERENCES (\w+) \(id\) ON DELETE CASCADE", body):
            children.setdefault(parent, []).append(table)

    def reached(table):
        for child in children.get(table, []):
            yield child
            yield from reached(child)

    assert list(reached("users")) == ["explorations", "exploration_versions", "candidates"]
    for table in children:
        found = list(reached(table))
        assert len(found) == len(set(found)), table
