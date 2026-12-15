"""FastAPI application: ``uvicorn api.main:app --reload`` from ``backend/``."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker

from agents.llm import LLMClient, LLMSettings, TyphoonClient
from api.routes import agent, analytics, dev, llm_settings, processes, simulation
from api.settings import Settings


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    llm: LLMClient | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Universal Process Intelligence API", version="0.4.0")
    engine = engine or create_engine(settings.database_url, pool_pre_ping=True)
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker(engine, expire_on_commit=False)
    if llm is None:
        env_settings = LLMSettings.from_env()  # None without TYPHOON_API_KEY
        llm = TyphoonClient(env_settings) if env_settings else None
    app.state.llm = llm  # server-wide key from env (fallback)
    app.state.llm_factory = llm_settings.default_llm_factory  # per-org keys
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(processes.router)
    app.include_router(analytics.router)
    app.include_router(agent.router)
    app.include_router(llm_settings.router)
    app.include_router(simulation.router)
    app.include_router(dev.router)
    return app


def __getattr__(name: str) -> FastAPI:
    # Build the app lazily so importing this module (e.g. in tests) needs no env.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
