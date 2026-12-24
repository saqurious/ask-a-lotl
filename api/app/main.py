"""The HTTP API. Run from the repository root:

    uv run --project api uvicorn app.main:app --app-dir api

Sign-in is off by default (AUTH_MODE, see app/auth/current_user.py), so keep it on this machine.
In Azure, App Service signs people in.
"""
import logging
from contextlib import asynccontextmanager
from http import HTTPStatus
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import make_url
from sqlalchemy.exc import InterfaceError, OperationalError, ProgrammingError
from starlette.exceptions import HTTPException
from starlette.types import Scope

from app.auth.current_user import DATABASE_DOWN, signed_in
from app.clients.alerts import AlertRule
from app.clients.openalex import OpenAlexClient
from app.config import Settings, get_settings
from app.db.engine import DatabaseProvider
from app.db.repository import NotFound
from app.pipeline.generate import Model
from app.pipeline.retrieve import FileCache
from app.routes import admin, candidates, explorations, health, me
from app.runtime import Runtime
from app.schemas.api import Problem
from app.telemetry import tracing

log = logging.getLogger("app")


class _ConsoleHandler(logging.StreamHandler):
    """Marks our handler, because telemetry adds one of its own to the same logger."""


def _configure_logging() -> None:
    log.setLevel(logging.INFO)
    if not any(isinstance(h, _ConsoleHandler) for h in log.handlers):
        handler = _ConsoleHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)


def _problem(status: int, detail: str) -> JSONResponse:
    body = Problem(status=status, title=HTTPStatus(status).phrase, detail=detail)
    return JSONResponse(body.model_dump(), status, media_type="application/problem+json")


class _WebFiles(StaticFiles):
    """The built web app. Vite puts a hash in the names under assets/, so those never change;
    the rest is checked each time, so that a new release shows at once.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        hashed = Path(path).parts[:1] == ("assets",)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache")
        return response


def create_app(settings: Settings | None = None, openalex: OpenAlexClient | None = None,
               model: Model | None = None) -> FastAPI:
    """Build the app. Tests pass in their own settings, search client and model."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _configure_logging()
        config = settings or get_settings()
        app.state.settings = config
        app.state.cache = FileCache(config.retrieval_cache_dir)
        app.state.databases = DatabaseProvider(config.database_url, config.database_auth)
        # Azure SQL is opened by the first request that needs it: opening it here would wake a
        # paused database, and use its free allowance, every time the app starts.
        if make_url(config.database_url).get_backend_name() != "mssql":
            await app.state.databases.get()  # starts without it, so /healthz can answer
        # Makes the search and model clients when first needed, from the settings in force then.
        app.state.runtime = Runtime(config, openalex, model)
        app.state.alerts = AlertRule(config.alert_rule_id) if config.alert_rule_id else None
        try:
            yield
        finally:
            await app.state.runtime.close()
            if app.state.alerts:
                await app.state.alerts.close()
            await app.state.databases.close()

    tracing.configure((settings or get_settings()).applicationinsights_connection_string)
    # Looked up on the module because configuring replaces the class with a traced one.
    # The API description is added below, so that it also asks who is there: with Google on,
    # App Service no longer does.
    app = FastAPI(title="Ask-a-Lotl API", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(health.router)
    app.include_router(explorations.router)
    app.include_router(candidates.router)
    app.include_router(me.router)
    app.include_router(admin.router)

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound) -> JSONResponse:
        return _problem(404, str(exc))

    @app.exception_handler(HTTPException)
    async def http_problem(request: Request, exc: HTTPException) -> JSONResponse:
        return _problem(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"][1:]) or "body"
        return _problem(422, f"{where}: {first['msg']}")

    # A database can also fail after it was opened, for example when the app's sign-in to it
    # is taken away. The 503 is what the "database unavailable" alert counts.
    async def database_failed(request: Request, exc: Exception) -> JSONResponse:
        log.error("database request failed", exc_info=exc)
        return _problem(503, DATABASE_DOWN)

    for error in (OperationalError, InterfaceError, ProgrammingError):
        app.add_exception_handler(error, database_failed)

    # Anything else still gets an answer the page can show, instead of looking like no API at
    # all. The server logs the error after this.
    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        return _problem(500, "Something went wrong in the API. The API log has the reason.")

    signed_in_only = [Depends(signed_in)]

    @app.get("/openapi.json", include_in_schema=False, dependencies=signed_in_only)
    async def description() -> JSONResponse:
        return JSONResponse(app.openapi())

    @app.get("/docs", include_in_schema=False, dependencies=signed_in_only)
    async def docs() -> HTMLResponse:
        return get_swagger_ui_html(openapi_url="/openapi.json", title=app.title)

    web = (settings or get_settings()).web_dir
    if web.is_dir():  # last, so that the API's own paths come first
        app.mount("/", _WebFiles(directory=web, html=True), name="web")

    return app


app = create_app()
