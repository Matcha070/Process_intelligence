"""The production server: one app serving the frontend and the API behind HTTP Basic."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.server import ServerSettings, create_server


def _stub_api() -> FastAPI:
    api = FastAPI()

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return api


def _basic(user: str, pw: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


@pytest.fixture
def static(tmp_path: Path) -> Path:
    (tmp_path / "index.html").write_text("<!doctype html><title>UPI</title>", encoding="utf-8")
    return tmp_path


def test_basic_auth_protects_web_and_api(static: Path) -> None:
    app = create_server(ServerSettings(static, ("demo", "s3cret pw")), api=_stub_api())
    c = TestClient(app)
    for path in ("/", "/api/health"):
        r = c.get(path)
        assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
        assert c.get(path, headers=_basic("demo", "wrong")).status_code == 401
        assert c.get(path, headers=_basic("demo", "s3cret pw")).status_code == 200
    assert c.get("/", headers={"Authorization": "Basic !!!"}).status_code == 401
    assert c.get("/healthz").status_code == 200  # host health checks need no password
    assert "UPI" in c.get("/", headers=_basic("demo", "s3cret pw")).text


def test_open_mode_serves_without_password(static: Path) -> None:
    c = TestClient(create_server(ServerSettings(static, None), api=_stub_api()))
    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/").status_code == 200


def test_refuses_to_start_without_login(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("UPI_BASIC_AUTH_USER", "UPI_BASIC_AUTH_PASSWORD", "UPI_ALLOW_NO_LOGIN"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(RuntimeError, match="No login"):
        ServerSettings.from_env()
    monkeypatch.setenv("UPI_BASIC_AUTH_USER", "demo")
    with pytest.raises(RuntimeError, match="both"):
        ServerSettings.from_env()
    monkeypatch.setenv("UPI_BASIC_AUTH_PASSWORD", "pw")
    assert ServerSettings.from_env().basic_auth == ("demo", "pw")
    monkeypatch.delenv("UPI_BASIC_AUTH_USER")
    monkeypatch.delenv("UPI_BASIC_AUTH_PASSWORD")
    monkeypatch.setenv("UPI_ALLOW_NO_LOGIN", "1")
    assert ServerSettings.from_env().basic_auth is None
