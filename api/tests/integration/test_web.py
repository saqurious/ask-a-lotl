"""The built web app, served by the API."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def client(tmp_path, web):
    settings = Settings(_env_file=None, retrieval_cache_dir=tmp_path, openalex_api_key="",
                        llm_model="", web_dir=web,
                        database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db")
    return TestClient(create_app(settings, object(), object()))


def test_serves_the_web_app_beside_the_api(tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>Ask-a-Lotl</title>")
    (web / "assets" / "index-abc.js").write_text("1")
    with client(tmp_path, web) as api:
        page = api.get("/")
        assert "Ask-a-Lotl" in page.text and page.headers["cache-control"] == "no-cache"
        assert "immutable" in api.get("/assets/index-abc.js").headers["cache-control"]
        assert api.get("/healthz").json() == {"status": "ok"}
        assert api.get("/v1/explorations").json() == []
        assert api.get("/docs").status_code == 200
        missing = api.get("/v1/nothing")
        assert missing.status_code == 404
        assert missing.headers["content-type"] == "application/problem+json"
        assert api.get("/..%2Ft.db").status_code == 404  # nothing outside the folder


def test_works_without_a_web_app(tmp_path):
    with client(tmp_path, tmp_path / "absent") as api:
        assert api.get("/").status_code == 404 and api.get("/healthz").status_code == 200
