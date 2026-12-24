"""The Admin page's API: who may use it, what a change does, and that keys never come back."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from test_api import FakeModel, events, fake_openalex, raw_work
from test_signin import ANN, BEN

from app.clients.alerts import AlertError, AlertRule
from app.clients.keyvault import KeyVault, KeyVaultError
from app.clients.openalex import OpenAlexClient
from app.config import Settings
from app.db import saved_settings
from app.main import create_app

URL = "/v1/admin/settings"
NEW_URL = "https://other.example/v1"


class FakeVault:
    def __init__(self):
        self.secrets, self.reads, self.broken = {}, 0, False

    async def get(self, name):
        self.reads += 1
        return self.secrets[name]

    async def set(self, name, value):
        if self.broken:
            raise KeyVaultError("Key Vault refused the request (HTTP 403).")
        self.secrets[name] = value

    async def close(self):
        pass


def settings_for(tmp_path, **changes) -> Settings:
    values = {"retrieval_cache_dir": tmp_path, "llm_model": "start-model", "llm_api_key": "env-key",
              "openalex_api_key": "env-search", "llm_base_url": "https://first.example/v1",
              "database_url": f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db"}
    return Settings(_env_file=None, **(values | changes))


def search_client(key, base_url, retries=3):
    """Accepts any key but "wrong"."""
    def answer(request: httpx.Request) -> httpx.Response:
        if request.headers["authorization"] == "Bearer wrong":
            return httpx.Response(401, text="Invalid API key")
        return httpx.Response(200, json={"results": [raw_work(n) for n in range(20)]})

    return OpenAlexClient(key, base_url, transport=httpx.MockTransport(answer), retries=0)


@pytest.fixture
def local(tmp_path):
    """No sign-in, as on the owner's machine. The clients are the real ones."""
    with TestClient(create_app(settings_for(tmp_path))) as client:
        client.app.state.runtime.new_openalex = search_client
        yield client


@pytest.fixture
def azure(tmp_path, monkeypatch):
    monkeypatch.setenv("WEBSITE_AUTH_ENABLED", "True")
    settings = settings_for(tmp_path, auth_mode="appservice")
    with TestClient(create_app(settings, fake_openalex(), FakeModel())) as client:
        client.app.state.runtime.new_openalex = search_client
        client.app.state.runtime.vault = FakeVault()
        assert client.get("/v1/me", headers=ANN).json()["admin"]  # first in: the owner
        yield client


def change(client, headers=None, **body):
    return client.patch(URL, json=body, headers=headers or {})


def built(client):
    """What the next exploration would use."""
    runtime = client.app.state.runtime
    return client.portal.call(runtime.clients, client.app.state.databases.db)


def stored(client):
    return client.portal.call(saved_settings.load, client.app.state.databases.db)


def test_only_the_owner_gets_in(azure):
    assert azure.get(URL, headers=ANN).status_code == 200
    assert azure.get("/v1/me", headers=BEN).json()["admin"] is False
    for headers, status in [(BEN, 403), ({}, 401)]:
        assert azure.get(URL, headers=headers).status_code == status
        reply = change(azure, headers, values={"llm_model": "x"})
        assert reply.status_code == status
    assert stored(azure) == {}


def test_a_change_applies_without_a_restart(local):
    settings, _, model = built(local)
    assert (settings.llm_model, model.model) == ("start-model", "start-model")

    reply = change(local, values={"llm_model": " new-model ", "retrieval_min_year": 2024})
    assert reply.status_code == 200
    assert reply.json()["values"]["llm_model"] == "new-model"
    assert reply.json()["defaults"]["llm_model"] == "start-model"
    assert reply.json()["changed"] == ["llm_model", "retrieval_min_year"]
    settings, _, model = built(local)
    assert (settings.retrieval_min_year, model.model) == (2024, "new-model")

    reply = change(local, reset=["llm_model"], values={"retrieval_min_year": 0})  # both default
    assert reply.json()["changed"] == []
    assert built(local)[2].model == "start-model"


@pytest.mark.parametrize("body", [
    {"values": {"llm_model": ""}},
    {"values": {"max_users": 50}},
    {"values": {"daily_spend_cap_usd": -1}},
    {"values": {"llm_reasoning_effort": "lots"}},
    {"values": {"database_url": "sqlite:///elsewhere.db"}},
    {"values": {"auth_mode": "none"}},
    {"reset": ["auth_mode"]},
    {"values": {"llm_model": "x"}, "reset": ["llm_model"]},
    {"keys": {"llm_api_key": "two words"}},
    {"keys": {"llm_api_key": ""}},
])
def test_bad_changes_are_refused(local, body):
    assert change(local, **body).status_code == 422
    assert stored(local) == {}


def test_keys_are_used_but_never_sent_back(local):
    reply = change(local, keys={"llm_api_key": " sk-secret-1 ", "openalex_api_key": "oa-secret-2"})
    assert reply.status_code == 200
    for response in (reply, local.get(URL)):
        assert "secret" not in response.text and "env-key" not in response.text
        assert response.json()["keys"] == {"llm_api_key": True, "openalex_api_key": True}
    _, openalex, model = built(local)
    assert model._client.api_key == "sk-secret-1"
    assert openalex._http.headers["authorization"] == "Bearer oa-secret-2"


def test_a_refused_key_is_not_repeated_in_the_error(local):
    for keys in ({"llm_api_key": "sk hidden"}, {"openalex_api_key": "wrong"},
                 {"llm_api_key": 12345}, {"other_key": "sk-hidden"}):
        reply = change(local, keys=keys)
        assert reply.status_code == 422
        for value in keys.values():
            assert str(value) not in reply.json()["detail"]
    assert stored(local) == {}


def test_a_new_address_needs_its_key(local):
    reply = change(local, values={"llm_base_url": NEW_URL})
    assert reply.status_code == 422 and "key" in reply.json()["detail"]
    assert built(local)[2]._client.api_key == "env-key"
    assert str(built(local)[2]._client.base_url).startswith("https://first.example")

    ok = change(local, values={"llm_base_url": NEW_URL}, keys={"llm_api_key": "sk-other"})
    assert ok.status_code == 200
    model = built(local)[2]
    assert str(model._client.base_url).startswith(NEW_URL)
    assert model._client.api_key == "sk-other"

    # Neither half of the pair goes back on its own: a key would reach the wrong address.
    assert change(local, reset=["llm_base_url"]).status_code == 422
    assert change(local, reset=["llm_api_key"]).status_code == 422
    assert change(local, reset=["llm_base_url", "llm_api_key"]).status_code == 200
    model = built(local)[2]
    assert model._client.api_key == "env-key"
    assert str(model._client.base_url).startswith("https://first.example")


@pytest.mark.parametrize("address", [
    "ftp://x.example", "x.example/v1", "https://", "https://user:pw@x.example",
    "https://x.example/v1?a=b", "https://x.example:abc/v1",
])
def test_bad_addresses_are_refused(local, address):
    reply = change(local, values={"llm_base_url": address}, keys={"llm_api_key": "sk-1"})
    assert reply.status_code == 422


def test_a_local_model_may_use_http_here_but_not_on_azure(local, azure):
    body = {"values": {"llm_base_url": "http://localhost:11434/v1"},
            "keys": {"llm_api_key": "local"}}
    assert change(local, **body).status_code == 200
    assert change(azure, ANN, **body).status_code == 422


def test_on_azure_keys_go_to_key_vault_not_the_database(azure):
    vault = azure.app.state.runtime.vault
    reply = change(azure, ANN, values={"llm_base_url": NEW_URL},
                   keys={"llm_api_key": "sk-vaulted", "openalex_api_key": "oa-vaulted"})
    assert reply.status_code == 200
    assert vault.secrets == {"llm-api-key": "sk-vaulted", "openalex-api-key": "oa-vaulted"}
    assert "vaulted" not in json.dumps({k: v[0] for k, v in stored(azure).items()})
    assert change(azure, ANN, reset=["llm_api_key"]).status_code == 422


def test_a_saved_key_is_read_from_key_vault_after_a_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("WEBSITE_AUTH_ENABLED", "True")
    settings = settings_for(tmp_path, auth_mode="appservice")
    vault = FakeVault()
    for start in (1, 2):
        with TestClient(create_app(settings)) as client:
            client.app.state.runtime.vault = vault
            client.get("/v1/me", headers=ANN)
            if start == 1:
                change(client, ANN, keys={"llm_api_key": "sk-new"})
            assert built(client)[2]._client.api_key == "sk-new"
            built(client)
    assert vault.reads == 2  # once per start, then remembered


def test_nothing_changes_if_key_vault_refuses(azure):
    azure.app.state.runtime.vault.broken = True
    reply = change(azure, ANN, values={"llm_model": "x"}, keys={"llm_api_key": "sk-secret"})
    assert reply.status_code == 502 and "sk-secret" not in reply.text
    assert stored(azure) == {}


def test_the_model_key_is_written_last(azure):
    vault, written = azure.app.state.runtime.vault, []

    async def record(name, value):
        if name == "openalex-api-key":
            raise KeyVaultError("refused")
        written.append(name)

    vault.set = record
    change(azure, ANN, values={"llm_base_url": NEW_URL},
           keys={"llm_api_key": "sk-1", "openalex_api_key": "oa-1"})
    assert written == [] and stored(azure) == {}


def test_without_key_vault_azure_keeps_no_keys(azure):
    azure.app.state.runtime.vault = None
    assert azure.get(URL, headers=ANN).json()["keys_editable"] is False
    reply = change(azure, ANN, keys={"llm_api_key": "sk-1"})
    assert reply.status_code == 422 and "full deployment" in reply.json()["detail"]
    assert change(azure, ANN, values={"llm_base_url": NEW_URL}).status_code == 422
    assert change(azure, ANN, values={"llm_model": "x"}).status_code == 200


def test_a_wrong_key_at_start_can_be_put_right(tmp_path):
    with TestClient(create_app(settings_for(tmp_path, openalex_api_key=""))) as client:
        client.app.state.runtime.new_openalex = search_client
        reply = client.post("/v1/explorations", json={"interests": "reefs"})
        assert reply.status_code == 503 and "OPENALEX_API_KEY" in reply.json()["detail"]
        assert change(client, keys={"openalex_api_key": "oa-1"}).status_code == 200
        assert built(client)[1]._http.headers["authorization"] == "Bearer oa-1"


def test_the_places_and_the_spending_cap_follow(azure):
    assert change(azure, ANN, values={"max_users": 1}).status_code == 200
    assert azure.get("/v1/me", headers=BEN).json()["has_place"] is False
    change(azure, ANN, values={"max_users": 2, "daily_spend_cap_usd": 0})
    assert azure.get("/v1/me", headers=BEN).json()["has_place"] is True
    reply = azure.post("/v1/explorations", json={"interests": "reefs"}, headers=ANN)
    assert reply.status_code == 429
    change(azure, ANN, reset=["daily_spend_cap_usd"])
    reply = azure.post("/v1/explorations", json={"interests": "reefs"}, headers=ANN)
    assert events(reply)[-1][0] == "done"


def test_key_vault_calls():
    seen = []

    class Credential:
        def get_token(self, scope):
            assert scope == "https://vault.azure.net/.default"
            return type("Token", (), {"token": "t0"})

    def answer(request):
        seen.append((request.method, str(request.url), request.headers["authorization"]))
        if request.url.path.endswith("/denied"):
            return httpx.Response(403, text="sk-do-not-repeat")
        return httpx.Response(200, json={"value": "v1"})

    async def use():
        vault = KeyVault("https://kv.vault.azure.net/", Credential(), httpx.MockTransport(answer))
        await vault.set("llm-api-key", "v1")
        assert await vault.get("llm-api-key") == "v1"
        with pytest.raises(KeyVaultError) as refused:
            await vault.set("denied", "sk-do-not-repeat")
        assert "sk-do-not-repeat" not in str(refused.value) and "403" in str(refused.value)
        await vault.close()

    import asyncio
    asyncio.run(use())
    assert seen[0] == ("PUT", "https://kv.vault.azure.net/secrets/llm-api-key?api-version=7.4",
                       "Bearer t0")


class FakeRule:
    def __init__(self):
        self.value, self.broken = False, False

    async def paused(self):
        if self.broken:
            raise AlertError("Azure Monitor refused the request (HTTP 403).")
        return self.value

    async def set_paused(self, paused):
        await self.paused()
        self.value = paused

    async def close(self):
        pass


ALERTS = "/v1/admin/alerts"


def test_the_owner_pauses_and_resumes_alerts(azure):
    rule = azure.app.state.alerts = FakeRule()
    assert azure.get(ALERTS, headers=ANN).json() == {"available": True, "paused": False}
    for paused in (True, False):
        reply = azure.patch(ALERTS, json={"paused": paused}, headers=ANN)
        assert reply.json() == {"available": True, "paused": paused} and rule.value is paused

    azure.get("/v1/me", headers=BEN)
    assert azure.get(ALERTS, headers=BEN).status_code == 403
    assert azure.patch(ALERTS, json={"paused": True}, headers=BEN).status_code == 403
    assert azure.patch(ALERTS, json={"paused": True}).status_code == 401
    assert rule.value is False


def test_alerts_that_cannot_be_reached_or_do_not_exist(local, azure):
    assert local.get(ALERTS).json() == {"available": False, "paused": False}
    assert local.patch(ALERTS, json={"paused": True}).status_code == 409
    azure.app.state.alerts = FakeRule()
    azure.app.state.alerts.broken = True
    assert azure.get(ALERTS, headers=ANN).status_code == 502
    assert azure.patch(ALERTS, json={"paused": True}, headers=ANN).status_code == 502
    # The settings do not depend on it.
    assert azure.get(URL, headers=ANN).status_code == 200


def test_alert_rule_calls():
    seen, rule_id = [], "/subscriptions/s/resourceGroups/g/providers/Microsoft.Insights/x/lotl"

    class Credential:
        def get_token(self, scope):
            assert scope == "https://management.azure.com/.default"
            return type("Token", (), {"token": "t0"})

    def answer(request):
        seen.append((request.method, str(request.url), request.content))
        return httpx.Response(200, json={"properties": {"enabled": True}})

    async def use():
        rule = AlertRule(rule_id, Credential(), httpx.MockTransport(answer))
        assert await rule.paused() is False
        await rule.set_paused(True)
        await rule.close()

    import asyncio
    asyncio.run(use())
    address = f"https://management.azure.com{rule_id}?api-version=2023-12-01"
    assert seen[0][:2] == ("GET", address)
    assert seen[1][:2] == ("PATCH", address)
    assert json.loads(seen[1][2]) == {"properties": {"enabled": False}}


def test_a_refused_alert_call_names_the_error():
    class Credential:
        def get_token(self, scope):
            return type("Token", (), {"token": "t0"})

    def refuse(request):
        return httpx.Response(403, json={"error": {"code": "AuthorizationFailed", "message": "x"}})

    async def use():
        rule = AlertRule("/subscriptions/s/x", Credential(), httpx.MockTransport(refuse))
        with pytest.raises(AlertError, match="HTTP 403, AuthorizationFailed"):
            await rule.paused()
        await rule.close()

    import asyncio
    asyncio.run(use())
