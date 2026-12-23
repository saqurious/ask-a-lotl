"""With App Service sign-in on: who gets in, and that each person sees only their own."""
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
    assert api.get("/v1/me", headers=ANN).json() == {"name": "ann@example.com"}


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
