"""The HTTP API. Run from the repository root:

    uv run --project api uvicorn app.main:app --app-dir api

There is no sign-in or spending limit yet, so keep it on this machine.
"""
import logging
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.clients.llm import LLMClient, LLMError
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import Settings, get_settings
from app.pipeline.generate import Model
from app.pipeline.retrieve import FileCache
from app.routes import explorations, health
from app.schemas.api import Problem

log = logging.getLogger("app")


def _configure_logging() -> None:
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)


def _problem(status: int, detail: str) -> JSONResponse:
    body = Problem(status=status, title=HTTPStatus(status).phrase, detail=detail)
    return JSONResponse(body.model_dump(), status, media_type="application/problem+json")


def create_app(settings: Settings | None = None, openalex: OpenAlexClient | None = None,
               model: Model | None = None) -> FastAPI:
    """Build the app. Tests pass in their own settings, search client and model."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        _configure_logging()
        config = settings or get_settings()
        app.state.settings = config
        app.state.cache = FileCache(config.retrieval_cache_dir)
        app.state.config_problem = ""
        owned = []  # clients made here are closed here
        try:
            app.state.openalex = openalex
            if openalex is None:
                app.state.openalex = OpenAlexClient(config.openalex_api_key,
                                                    config.openalex_base_url)
                owned.append(app.state.openalex)
            app.state.model = model
            if model is None:
                app.state.model = LLMClient(config.llm_base_url, config.llm_api_key,
                                            config.llm_model, config.llm_reasoning_effort)
                owned.append(app.state.model)
        except (OpenAlexError, LLMError) as err:  # start anyway, so /healthz can answer
            app.state.config_problem = str(err)
            log.error("not configured: %s", err)
        try:
            yield
        finally:
            for client in owned:
                await client.__aexit__(None, None, None)

    app = FastAPI(title="Ask-a-Lotl API", version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(explorations.router)

    @app.exception_handler(HTTPException)
    async def http_problem(request: Request, exc: HTTPException) -> JSONResponse:
        return _problem(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"][1:]) or "body"
        return _problem(422, f"{where}: {first['msg']}")

    return app


app = create_app()
