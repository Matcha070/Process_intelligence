"""Per-organization LLM key entered in the web app (ADR-016). Needs TEST_DATABASE_URL."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from agents.llm import LLMError
from services import secrets
from tests.agent.test_agent import ScriptedLLM
from tests.api.test_agent_api import PLAN, _loaded
from tests.api.test_api import TEST_DB_URL, _org, client  # noqa: F401

KEY = "sk-test-NOT-A-REAL-KEY-1234abcd"


@pytest.fixture(autouse=True)
def server_secret(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UPI_SECRET_KEY", Fernet.generate_key().decode())
    secrets.reset_cache()
    yield
    secrets.reset_cache()


def test_save_mask_use_and_delete_key(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    client.app.state.llm = None  # no server-wide key
    assert client.get("/settings/llm", headers=h).json()["source"] == "none"

    r = client.put("/settings/llm", json={"api_key": KEY, "model": "typhoon-x"}, headers=h)
    assert r.status_code == 200, r.text
    assert KEY not in r.text
    body = r.json()
    assert body == body | {"configured": True, "source": "organization", "key_hint": "••••abcd",
                           "model": "typhoon-x"}  # fmt: skip
    assert KEY not in client.get("/settings/llm", headers=h).text

    admin = create_engine(TEST_DB_URL)
    with admin.connect() as conn:
        stored = conn.execute(text("SELECT encrypted_api_key FROM llm_credentials")).scalar_one()
    admin.dispose()
    assert KEY not in stored and secrets.decrypt(stored) == KEY

    seen = {}

    def factory(settings):
        seen["key"], seen["model"] = settings.api_key, settings.model
        return ScriptedLLM({"q": PLAN})

    client.app.state.llm_factory = factory
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": "q"}, headers=h)
    assert r.status_code == 200, r.text
    assert seen == {"key": KEY, "model": "typhoon-x"}
    assert r.json()["model"] == "typhoon-x"

    assert client.delete("/settings/llm", headers=h).json()["source"] == "none"
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": "q"}, headers=h)
    assert r.status_code == 503


def test_key_is_per_organization(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    client.app.state.llm = None
    client.put("/settings/llm", json={"api_key": KEY}, headers=h)
    other = _org(client, "Org B")
    assert client.get("/settings/llm", headers=other).json()["configured"] is False
    assert client.post("/settings/llm/test", headers=other).status_code == 503


def test_connection_test_reports_failure(client: TestClient) -> None:  # noqa: F811
    h, _ = _loaded(client)

    class Rejects:
        def chat(self, messages, *, temperature=0.0):
            raise LLMError("LLM answered HTTP 401")

    client.app.state.llm_factory = lambda settings: Rejects()
    client.put("/settings/llm", json={"api_key": KEY}, headers=h)
    out = client.post("/settings/llm/test", headers=h).json()
    assert out["ok"] is False and "401" in out["message"]

    class Ok:
        def chat(self, messages, *, temperature=0.0):
            return "OK"

    client.app.state.llm_factory = lambda settings: Ok()
    assert client.post("/settings/llm/test", headers=h).json()["ok"] is True


def test_invalid_key_and_rotated_server_key(
    client: TestClient,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h, pid = _loaded(client)
    assert (
        client.put("/settings/llm", json={"api_key": "has space 12345"}, headers=h).status_code
        == 422
    )
    assert client.put("/settings/llm", json={"api_key": KEY, "model": "bad model!"},
                      headers=h).status_code == 422  # fmt: skip
    client.put("/settings/llm", json={"api_key": KEY}, headers=h)
    monkeypatch.setenv("UPI_SECRET_KEY", Fernet.generate_key().decode())
    secrets.reset_cache()
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": "q"}, headers=h)
    assert r.status_code == 503 and "enter it again" in r.json()["detail"]
