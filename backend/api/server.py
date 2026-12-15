"""Production entry point: the web app and the API as one service.

``uvicorn api.server:app`` serves the built frontend at ``/`` and the API at
``/api`` (the same paths the Vite dev proxy uses), so one container is enough.

There is no real login yet (ADR-010), so a shared deployment must sit behind a
password: set ``UPI_BASIC_AUTH_USER`` and ``UPI_BASIC_AUTH_PASSWORD`` and every
request except ``/healthz`` needs them (HTTP Basic, the browser asks once).
The server refuses to start without them unless ``UPI_ALLOW_NO_LOGIN=1`` is set,
which is meant only for a machine nobody else can reach (docker compose binds
to 127.0.0.1). See ADR-018.
"""

from __future__ import annotations

import base64
import binascii
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from api.main import create_app

REALM = "Universal Process Intelligence"


@dataclass(frozen=True)
class ServerSettings:
    static_dir: Path | None
    basic_auth: tuple[str, str] | None

    @classmethod
    def from_env(cls) -> ServerSettings:
        user = os.environ.get("UPI_BASIC_AUTH_USER", "")
        password = os.environ.get("UPI_BASIC_AUTH_PASSWORD", "")
        if bool(user) != bool(password):
            raise RuntimeError("set both UPI_BASIC_AUTH_USER and UPI_BASIC_AUTH_PASSWORD")
        if not user and os.environ.get("UPI_ALLOW_NO_LOGIN") != "1":
            raise RuntimeError(
                "No login is configured. Set UPI_BASIC_AUTH_USER and UPI_BASIC_AUTH_PASSWORD, "
                "or UPI_ALLOW_NO_LOGIN=1 on a machine only you can reach."
            )
        static = os.environ.get("UPI_STATIC_DIR")
        return cls(
            static_dir=Path(static) if static else None,
            basic_auth=(user, password) if user else None,
        )


def _authorized(header: str | None, expected: tuple[str, str]) -> bool:
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return False
    user, sep, password = decoded.partition(":")
    if not sep:
        return False
    # Compare both parts in constant time; `&` (not `and`) so neither short-circuits.
    ok_user = secrets.compare_digest(user.encode(), expected[0].encode())
    ok_pw = secrets.compare_digest(password.encode(), expected[1].encode())
    return ok_user & ok_pw


def create_server(settings: ServerSettings | None = None, api: FastAPI | None = None) -> FastAPI:
    settings = settings or ServerSettings.from_env()
    root = FastAPI(title="Universal Process Intelligence", docs_url=None, redoc_url=None)

    @root.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    if settings.basic_auth is not None:
        expected = settings.basic_auth

        @root.middleware("http")
        async def basic_auth(request: Request, call_next):  # noqa: ANN001, ANN202
            if request.url.path == "/healthz" or _authorized(
                request.headers.get("authorization"), expected
            ):
                return await call_next(request)
            return Response(status_code=401, headers={"WWW-Authenticate": f'Basic realm="{REALM}"'})

    root.mount("/api", api or create_app())
    if settings.static_dir is not None:
        root.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    else:

        @root.get("/", include_in_schema=False)
        def no_frontend() -> JSONResponse:
            return JSONResponse({"detail": "frontend not built; API is at /api/docs"})

    return root


def __getattr__(name: str) -> FastAPI:
    if name == "app":
        global app
        app = create_server()
        return app
    raise AttributeError(name)
