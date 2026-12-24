"""With App Service sign-in on: who gets in, and that each person sees only their own."""
import asyncio
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from test_api import FakeModel, events, fake_openalex

from app.config import Settings
from app.main import create_app


def person(oid: str) -> dict:
    """The headers App Service adds for a signed-in Microsoft account."""
    return {"x-ms-client-principal-id": oid, "x-ms-client-principal-idp": "aad",
            "x-ms-client-principal-name": f"{oid}@example.com"}


ANN, BEN = person("ann"), person("ben")


def google(sub: str) -> dict:
    return {**person(sub), "x-ms-client-principal-idp": "google"}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("WEBSITE_AUTH_ENABLED", "True")
    settings = Settings(_env_file=None, auth_mode="appservice", retrieval_cache_dir=tmp_path,
                        openalex_api_key="", llm_model="",
                        database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db")
    with TestClient(create_app(settings, fake_openalex(), FakeModel())) as client:
        yield client


def make(api, who) -> tuple[str, str]:
    reply = api.post("/v1/explorations", json={"interests": "biochar, runoff"}, headers=who)
    done = events(reply)[-1][1]
    return done["exploration_id"], done["version_id"]


def test_nobody_gets_in_unsigned(api):
    calls = [("get", "/v1/me"), ("get", "/v1/explorations"), ("post", "/v1/explorations")]
    other = {**ANN, "x-ms-client-principal-idp": "github"}
    for method, path in calls:
        for headers in ({}, other):
            reply = api.request(method, path, json={"interests": "reefs"}, headers=headers)
            assert reply.status_code == 401
            assert reply.headers["content-type"] == "application/problem+json"
    assert api.get("/healthz").status_code == 200


def test_closed_if_sign_in_is_switched_off(api, monkeypatch):
    monkeypatch.delenv("WEBSITE_AUTH_ENABLED")
    assert api.get("/v1/explorations", headers=ANN).status_code == 503


def test_says_who_is_signed_in(api):
    assert api.get("/v1/me", headers=ANN).json()["name"] == "ann@example.com"


def test_each_person_sees_only_their_own(api):
    exploration, version = make(api, ANN)
    base = f"/v1/explorations/{exploration}"
    assert api.post(f"{base}/save", json={}, headers=ANN).status_code == 200
    added = api.post(f"{base}/candidates", headers=ANN,
                     json={"version_id": version, "gap_id": "g1"})
    candidate = f"/v1/candidates/{added.json()['id']}"

    assert api.get("/v1/explorations", headers=BEN).json() == []
    for method, path, body in [
        ("get", base, None), ("patch", base, {"title": "Mine"}), ("delete", base, None),
        ("post", f"{base}/save", {}), ("post", f"{base}/regenerate", {}),
        ("post", f"{base}/candidates", {"version_id": version, "gap_id": "g1"}),
        ("patch", candidate, {"status": "lead"}), ("delete", candidate, None),
    ]:
        assert api.request(method, path, json=body, headers=BEN).status_code == 404, (method, path)

    mine = api.get("/v1/explorations", headers=ANN).json()
    assert len(mine) == 1 and mine[0]["title"] != "Mine" and len(mine[0]["candidates"]) == 1


CAT, DEE = person("cat"), person("dee")


def people(api) -> dict[str, dict]:
    """What the owner sees of the others, by name."""
    return {p["name"]: p for p in api.get("/v1/me", headers=ANN).json()["people"]}


def test_only_the_first_three_get_a_place(api):
    for who in (ANN, BEN, CAT):
        assert api.get("/v1/me", headers=who).json()["has_place"] is True

    mine = api.get("/v1/me", headers=DEE).json()
    assert mine == {"name": "dee@example.com", "has_place": False, "admin": False, "places": 3,
                    "people": None}
    for method, path in [("get", "/v1/explorations"), ("post", "/v1/explorations")]:
        reply = api.request(method, path, json={"interests": "reefs"}, headers=DEE)
        assert reply.status_code == 403 and "places" in reply.json()["detail"]
    assert api.get("/v1/explorations", headers=CAT).status_code == 200


def test_the_first_person_can_remove_and_let_back_in(api):
    api.get("/v1/me", headers=ANN)
    make(api, BEN)
    api.get("/v1/me", headers=CAT)
    assert sorted(people(api)) == ["ben@example.com", "cat@example.com"]
    assert api.get("/v1/me", headers=BEN).json()["people"] is None

    ben = f"/v1/people/{people(api)['ben@example.com']['id']}"
    cat = people(api)["cat@example.com"]["id"]
    for who, path in [(BEN, f"/v1/people/{cat}"), (CAT, ben)]:  # not the owner
        assert api.patch(path, json={"allowed": False}, headers=who).status_code == 403

    assert api.patch(ben, json={"allowed": False}, headers=ANN).status_code == 204
    assert api.get("/v1/explorations", headers=BEN).status_code == 403
    assert people(api)["ben@example.com"]["allowed"] is False

    assert api.get("/v1/me", headers=DEE).json()["has_place"] is True  # the freed place
    assert api.patch(ben, json={"allowed": True}, headers=ANN).status_code == 409
    dee = f"/v1/people/{people(api)['dee@example.com']['id']}"
    api.patch(dee, json={"allowed": False}, headers=ANN)
    assert api.patch(ben, json={"allowed": True}, headers=ANN).status_code == 204
    assert api.get("/v1/explorations", headers=BEN).status_code == 200


def test_the_owner_cannot_be_removed(api):
    api.get("/v1/me", headers=ANN)
    owner = api.portal.call(api.app.state.databases.db.people)[0].id
    reply = api.patch(f"/v1/people/{owner}", json={"allowed": False}, headers=ANN)
    assert reply.status_code == 404


def test_arriving_together_does_not_give_extra_places(api):
    async def arrive():
        db = await api.app.state.databases.get()
        names = [f"entra:{n}" for n in range(8)] + ["entra:0"]
        return await asyncio.gather(*(db.user_id(name, name, 3) for name in names))

    found = api.portal.call(arrive)
    assert len({user for user in found if user}) == 3
    assert found[0] == found[-1]  # the same person twice is one place


def test_google_and_microsoft_accounts_share_the_places(api):
    people = [ANN, google("gil"), google("ann")]  # the same ID at Google is someone else
    for who in people:
        assert api.get("/v1/explorations", headers=who).status_code == 200
    assert api.get("/v1/explorations", headers=google("late")).status_code == 403

    others = api.get("/v1/me", headers=ANN).json()["people"]
    assert [p["name"] for p in others] == ["gil@example.com", "ann@example.com"]
    gil = f"/v1/people/{others[0]['id']}"
    assert api.patch(gil, json={"allowed": False}, headers=ANN).status_code == 204
    assert api.get("/v1/explorations", headers=google("gil")).status_code == 403
    assert api.patch(gil, json={"allowed": True}, headers=ANN).status_code == 204
    assert api.get("/v1/explorations", headers=google("gil")).status_code == 200


def test_a_google_account_can_be_the_owner(api):
    assert api.get("/v1/me", headers=google("gil")).json()["admin"] is True
    assert api.get("/v1/me", headers=ANN).json()["admin"] is False


def test_every_route_but_the_health_check_asks_who_is_there(api):
    """With Google on, App Service lets unsigned requests through to the app."""
    asked = [("get", "/docs"), ("get", "/openapi.json")]
    for path, methods in api.app.openapi()["paths"].items():
        if path != "/healthz":
            asked += [(method, re.sub(r"{.*?}", str(uuid.uuid4()), path)) for method in methods]
    assert len(asked) > 10
    for method, path in asked:
        assert api.request(method, path, json={}).status_code == 401, (method, path)
    assert api.get("/docs", headers=ANN).status_code == 200
    assert "/v1/me" in api.get("/openapi.json", headers=ANN).json()["paths"]
