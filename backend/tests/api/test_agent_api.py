"""Agent endpoint end to end on the SIMULATED sample with a scripted LLM.

Needs TEST_DATABASE_URL. The API runs as a non-superuser role so RLS applies.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.agent.test_agent import ScriptedLLM
from tests.api.test_api import SAMPLE, _org, _process, _upload, client  # noqa: F401

PLAN = {
    "intent": "analysis",
    "tool_calls": [{"tool": "identify_bottlenecks", "args": {"segment_by": "warehouse_id"}}],
}


def _loaded(client: TestClient):  # noqa: F811
    h = _org(client, "Org A")
    pid = _process(client, h)
    assert _upload(client, h, pid, SAMPLE.read_bytes()).status_code == 201
    return h, pid


def test_agent_not_configured_answers_503(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    client.app.state.llm = None
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": "hi"}, headers=h)
    assert r.status_code == 503
    assert "TYPHOON_API_KEY" in r.json()["detail"]


def test_ask_returns_evidence_and_is_logged(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    q = "ขั้นไหนรอนานที่สุด"
    client.app.state.llm = ScriptedLLM({q: PLAN})
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": q}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "success"
    assert body["tool_trace"][0]["tool"] == "identify_bottlenecks"
    assert body["tool_trace"][0]["n_cases"] == 200
    hotspots = body["results"][0]["result"]["value"]["segment_hotspots"]
    assert ("Packing", "WH-B") in [(s["target"], s["segment"]) for s in hotspots[:3]]

    runs = client.get(f"/processes/{pid}/agent/runs", headers=h).json()
    assert len(runs) == 1 and runs[0]["input"] == q and runs[0]["status"] == "success"
    assert runs[0]["tool_trace"][0]["tool"] == "identify_bottlenecks"


def test_other_org_cannot_ask_or_read_runs(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    q = "ขั้นไหนรอนานที่สุด"
    client.app.state.llm = ScriptedLLM({q: PLAN})
    assert client.post(f"/processes/{pid}/agent/ask", json={"question": q}, headers=h).is_success
    other = _org(client, "Org B")
    r = client.post(f"/processes/{pid}/agent/ask", json={"question": q}, headers=other)
    assert r.status_code == 404
    assert client.get(f"/processes/{pid}/agent/runs", headers=other).json() == []
