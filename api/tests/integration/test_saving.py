"""Stored explorations, the shortlist and the spending cap.

Runs on SQLite. Set TEST_DATABASE_URL to run the same tests on a PostgreSQL or SQL Server
database kept for testing: its tables are dropped before each test.
"""
import asyncio
import os
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from test_api import FakeModel, events, fake_openalex

from app.config import Settings
from app.db.engine import Database
from app.db.entra import SCOPE, password_source
from app.db.models import Base, Candidate, Exploration, ExplorationVersion, User
from app.limits.spend import Ledger
from app.main import create_app

SERVER = os.environ.get("TEST_DATABASE_URL")


def _empty(url: str) -> None:
    async def run():
        engine = create_async_engine(url)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture
def settings(tmp_path):
    if SERVER:
        _empty(SERVER)
    url = SERVER or f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db"
    return Settings(_env_file=None, retrieval_cache_dir=tmp_path, openalex_api_key="",
                    llm_model="", database_url=url)


def client_for(settings, model=None):
    return TestClient(create_app(settings, fake_openalex(), model or FakeModel()))


def generate(client, path="/v1/explorations", **body):
    response = client.post(path, json=body or {"interests": "biochar, runoff"})
    name, data = events(response)[-1]
    assert name == "done", data
    return data["exploration_id"], data["version_id"]


def test_a_saved_exploration_comes_back_after_a_restart(settings):
    with client_for(settings) as client:
        eid, vid = generate(client)
        assert client.get("/v1/explorations").json() == []  # a draft is not listed
        added = client.post(f"/v1/explorations/{eid}/candidates",
                            json={"version_id": vid, "gap_id": "g1"}).json()
        assert added["title"] == "T" and len(added["papers"]) == 2 and added["theme"] == "L0"
        saved = client.post(f"/v1/explorations/{eid}/save", json={}).json()
        assert saved["title"] == "Hub" and saved["saved_at"].endswith("Z")

    with client_for(settings) as client:
        [listed] = client.get("/v1/explorations").json()
        assert listed["id"] == eid and listed["candidates"][0]["id"] == added["id"]
        loaded = client.get(f"/v1/explorations/{eid}").json()
        assert loaded["terms"] == ["biochar", "runoff"] and len(loaded["map"]["clusters"]) == 4
        assert loaded["map"]["clusters"][0]["gap"]["title"] == "T"


def test_shortlist_adds_once_and_has_one_lead(settings):
    with client_for(settings) as client:
        eid, vid = generate(client)
        add = lambda gap: client.post(f"/v1/explorations/{eid}/candidates",
                                      json={"version_id": vid, "gap_id": gap})
        first, second = add("g1").json(), add("g2").json()
        assert add("g1").json()["id"] == first["id"]
        assert add("g9").status_code == 404
        client.patch(f"/v1/candidates/{first['id']}", json={"status": "lead"})
        client.patch(f"/v1/candidates/{second['id']}", json={"status": "lead"})
        listed = client.get(f"/v1/explorations/{eid}").json()["candidates"]
        assert [c["status"] for c in listed] == ["saved", "lead"]
        assert client.delete(f"/v1/candidates/{first['id']}").status_code == 204
        assert len(client.get(f"/v1/explorations/{eid}").json()["candidates"]) == 1


def test_regenerating_adds_a_version_and_keeps_the_shortlist(settings):
    with client_for(settings) as client:
        eid, vid = generate(client)
        client.post(f"/v1/explorations/{eid}/candidates", json={"version_id": vid, "gap_id": "g1"})
        client.patch(f"/v1/explorations/{eid}", json={"title": "Mine"})
        same, newer = generate(client, f"/v1/explorations/{eid}/regenerate", interests=None)
        assert same == eid and newer != vid
        loaded = client.get(f"/v1/explorations/{eid}").json()
        assert loaded["version_id"] == newer and loaded["title"] == "Mine"
        assert [c["version_id"] for c in loaded["candidates"]] == [vid]


def test_deleting_removes_versions_and_candidates(settings):
    with client_for(settings) as client:
        eid, vid = generate(client)
        client.post(f"/v1/explorations/{eid}/candidates", json={"version_id": vid, "gap_id": "g1"})
        assert client.delete(f"/v1/explorations/{eid}").status_code == 204
        assert client.get(f"/v1/explorations/{eid}").status_code == 404

    async def left():
        db = await Database.open(settings.database_url)
        async with db.sessions() as session:
            found = [len((await session.scalars(select(t))).all())
                     for t in (Exploration, ExplorationVersion, Candidate)]
        await db.close()
        return found

    assert asyncio.run(left()) == [0, 0, 0]


def test_another_users_exploration_cannot_be_reached(settings):
    with client_for(settings) as client:
        generate(client)

    async def make():
        db = await Database.open(settings.database_url)
        async with db.sessions.begin() as session:
            other = User(external_subject="someone-else")
            session.add(other)
            await session.flush()
            row = Exploration(user_id=other.id, seed_terms=["x"])
            session.add(row)
            await session.flush()
            found = row.id
        await db.close()
        return found

    theirs = asyncio.run(make())
    with client_for(settings) as client:
        assert client.get(f"/v1/explorations/{theirs}").status_code == 404
        assert client.delete(f"/v1/explorations/{theirs}").status_code == 404
        assert client.post(f"/v1/explorations/{theirs}/regenerate", json={}).status_code == 404
        assert client.get(f"/v1/explorations/{uuid.uuid4()}").status_code == 404


class CountingModel(FakeModel):
    calls = 0

    async def complete(self, *args):
        self.calls += 1
        return await super().complete(*args)


def test_the_daily_cap_stops_new_model_calls(settings):
    # Each fake call uses 10 input and 5 output tokens, so it costs exactly 1 dollar here.
    capped = settings.model_copy(update={"llm_input_usd_per_mtok": 100_000,
                                         "llm_output_usd_per_mtok": 0,
                                         "daily_spend_cap_usd": 3, "llm_max_parallel": 1})
    model = CountingModel()
    with client_for(capped, model) as client:
        response = client.post("/v1/explorations", json={"interests": "biochar, runoff"})
        got = events(response)
        assert model.calls == 3  # the themes and two gaps; the other two gaps are skipped
        assert sum("spending limit" in data["note"] for name, data in got if name == "gap") == 2
        eid = got[-1][1]["exploration_id"]

        refused = client.post("/v1/explorations", json={"interests": "sleep"})
        assert refused.status_code == 429 and "limit" in refused.json()["detail"]
        assert model.calls == 3
        assert client.get(f"/v1/explorations/{eid}").status_code == 200  # still readable


def test_costs_recorded_at_the_same_moment_are_all_counted(settings):
    async def run():
        db = await Database.open(settings.database_url)
        ledger = Ledger(db, 100, input_usd_per_mtok=1_000_000, output_usd_per_mtok=0)
        await asyncio.gather(*(ledger.record(1, 0) for _ in range(12)))
        await ledger.record(1, 0)
        total = await ledger.spent_today()
        await db.close()
        return total

    assert asyncio.run(run()) == 13


def test_non_latin_text_is_kept(settings):
    title = "Biochar \u751f\u7269\u70ad \u03b2 \U0001f98e"
    with client_for(settings) as client:
        eid, _ = generate(client)
        saved = client.post(f"/v1/explorations/{eid}/save", json={"title": title}).json()
        assert saved["title"] == title
        assert client.get(f"/v1/explorations/{eid}").json()["title"] == title


def test_migrations_match_the_models(settings):
    async def differences():
        db = await Database.open(settings.database_url)
        async with db.engine.connect() as connection:
            found = await connection.run_sync(
                lambda c: compare_metadata(MigrationContext.configure(c), Base.metadata))
        await db.close()
        return found

    assert asyncio.run(differences()) == []


def test_a_database_that_was_not_ready_is_tried_again(settings, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the database folder should be")
    later = settings.model_copy(update={
        "database_url": f"sqlite+aiosqlite:///{blocker.as_posix()}/t.db"})
    with client_for(later) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/v1/explorations").status_code == 503
        blocker.unlink()
        assert client.get("/v1/explorations").status_code == 200


def test_the_azure_password_is_a_fresh_token_for_postgresql():
    class Token:
        token = "from-azure"

    class Credential:
        def __init__(self):
            self.asked = []

        def get_token(self, scope):
            self.asked.append(scope)
            return Token()

    credential = Credential()
    password = password_source(credential)
    assert asyncio.run(password()) == "from-azure"
    assert credential.asked == [SCOPE]
