"""HTTP API end to end: upload the sample CSV, then read map and variants.

Needs TEST_DATABASE_URL (a throwaway DB; it is migrated down and up). The API
runs as a temporary non-superuser role so row-level security really applies.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text

from api.main import create_app
from api.settings import Settings

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL not set")

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE = REPO_ROOT / "datasets" / "ecommerce" / "orders_events.csv"
TEMPLATE = "ecommerce/order_to_delivery"
ROLE = "upi_api_test_app"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    admin = create_engine(TEST_DB_URL)
    with admin.begin() as conn:
        conn.execute(text(f"DROP OWNED BY {ROLE}") if _role_exists(conn) else text("SELECT 1"))
        conn.execute(text(f"DROP ROLE IF EXISTS {ROLE}"))
        conn.execute(text(f"CREATE ROLE {ROLE} NOLOGIN"))
        conn.execute(
            text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}")
        )

    api_engine = create_engine(TEST_DB_URL)

    @event.listens_for(api_engine, "connect")
    def _as_app_role(dbapi_conn, _record) -> None:
        with dbapi_conn.cursor() as cur:
            cur.execute(f"SET ROLE {ROLE}")
        dbapi_conn.commit()

    settings = Settings(database_url=TEST_DB_URL, auth_mode="dev")
    with TestClient(create_app(settings, engine=api_engine)) as c:
        yield c
    api_engine.dispose()
    with admin.begin() as conn:
        conn.execute(text(f"DROP OWNED BY {ROLE}"))
        conn.execute(text(f"DROP ROLE {ROLE}"))
    admin.dispose()
    command.downgrade(cfg, "base")


def _role_exists(conn) -> bool:
    return bool(
        conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}).first()
    )


def _org(client: TestClient, name: str) -> dict[str, str]:
    r = client.post("/dev/organizations", json={"name": name})
    assert r.status_code == 201, r.text
    return {"X-Organization-Id": r.json()["id"]}


def _process(client: TestClient, h: dict[str, str]) -> str:
    r = client.post("/processes", json={"template_id": TEMPLATE}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, h, pid, data: bytes, **form):
    return client.post(
        f"/processes/{pid}/imports",
        files={"file": ("orders.csv", data, "text/csv")},
        data={k: json.dumps(v) for k, v in form.items()},
        headers=h,
    )


def test_requires_org_header(client: TestClient) -> None:
    assert client.get("/processes").status_code == 401
    assert (
        client.get("/processes", headers={"X-Organization-Id": str(uuid.uuid4())}).status_code
        == 401
    )


def test_disabled_auth_refuses() -> None:
    app = create_app(Settings(database_url=TEST_DB_URL or "", auth_mode="disabled"))
    with TestClient(app) as c:
        assert (
            c.get("/processes", headers={"X-Organization-Id": str(uuid.uuid4())}).status_code == 401
        )
        assert c.post("/dev/organizations", json={"name": "x"}).status_code == 404


def test_templates_listed(client: TestClient) -> None:
    ids = [t["id"] for t in client.get("/domain-templates").json()]
    assert TEMPLATE in ids


def test_upload_sample_then_map_and_variants(client: TestClient) -> None:
    h = _org(client, "Org A")
    pid = _process(client, h)

    r = _upload(client, h, pid, SAMPLE.read_bytes())
    assert r.status_code == 201, r.text
    job = r.json()
    dq = job["data_quality_summary"]
    assert job["status"] == "completed"
    assert dq["total_rows"] == 1820
    assert dq["total_cases"] == 200
    assert dq["metrics"]["mapping_coverage"] == 1.0  # every alias in the sample is mapped
    assert job["rows_imported"] == dq["imported_rows"] == dq["stored_rows"]

    proc = client.get(f"/processes/{pid}", headers=h).json()
    assert proc["case_count"] == 200
    assert proc["event_count"] == job["rows_imported"]

    m = client.get(f"/processes/{pid}/map", headers=h).json()
    assert m["n_cases"] == 200
    nodes = {n["activity"]: n for n in m["value"]["nodes"]}
    assert nodes["Order Placed"]["start_count"] > 150
    assert nodes["Picking"]["frequency"] == 209  # 200 + 5 pick_done + 4 picked
    assert m["assumptions"]
    edge = {(e["source"], e["target"]) for e in m["value"]["edges"]}
    assert ("Picking", "Packing") in edge

    filtered = client.get(f"/processes/{pid}/map?min_edge_frequency=50", headers=h).json()
    assert len(filtered["value"]["edges"]) < len(m["value"]["edges"])

    v = client.get(f"/processes/{pid}/variants?top_n=5", headers=h).json()
    assert v["n_cases"] == 200
    assert len(v["value"]["variants"]) == 5
    assert v["value"]["variants"][0]["n_cases"] >= v["value"]["variants"][1]["n_cases"]

    model = client.get(f"/processes/{pid}/model", headers=h).json()
    assert 0 < model["value"]["token_replay_fitness"] <= 1

    # Same file again: nothing new is stored.
    again = _upload(client, h, pid, SAMPLE.read_bytes()).json()
    assert again["data_quality_summary"]["already_imported_rows"] == job["rows_imported"]
    assert again["rows_imported"] == 0
    assert len(client.get(f"/processes/{pid}/imports", headers=h).json()) == 2


def test_other_org_cannot_see_process(client: TestClient) -> None:
    a, b = _org(client, "Org A"), _org(client, "Org B")
    pid = _process(client, a)
    assert _upload(client, a, pid, SAMPLE.read_bytes()).status_code == 201
    assert client.get(f"/processes/{pid}", headers=b).status_code == 404
    assert client.get(f"/processes/{pid}/map", headers=b).status_code == 404
    assert client.get(f"/processes/{pid}/imports", headers=b).json() == []
    assert client.get("/processes", headers=b).json() == []
    assert _upload(client, b, pid, SAMPLE.read_bytes()).status_code == 404


def test_custom_mapping_and_activity_override(client: TestClient) -> None:
    h = _org(client, "Org A")
    pid = _process(client, h)
    csv = (
        b"id,step,at\n"
        b"1,new_order,2026-10-01 09:00:00\n"
        b"1,Gift Wrap,2026-10-01 10:00:00\n"
        b"1,mystery,2026-10-01 11:00:00\n"
        b"1,complete,2026-10-02 09:00:00\n"
    )
    r = _upload(
        client,
        h,
        pid,
        csv,
        field_mapping={"case_id": "id", "activity": "step", "timestamp": "at"},
        activity_mapping={"Gift Wrap": "Packing"},
    )
    assert r.status_code == 201, r.text
    dq = r.json()["data_quality_summary"]
    assert dq["unmapped_activities"] == {"mystery": 1}
    acts = [
        n["activity"]
        for n in client.get(f"/processes/{pid}/map", headers=h).json()["value"]["nodes"]
    ]
    assert set(acts) == {"Order Placed", "Packing", "UNMAPPED:mystery", "Delivered"}
    # Naive times are read as Asia/Bangkok (config) and stored in UTC.
    v = client.get(f"/processes/{pid}/variants", headers=h).json()
    assert v["period"][0].startswith("2026-10-01T02:00:00")


def test_bad_mapping_fails_and_is_recorded(client: TestClient) -> None:
    h = _org(client, "Org A")
    pid = _process(client, h)
    r = _upload(client, h, pid, b"a,b\n1,2\n")
    assert r.status_code == 422
    jobs = client.get(f"/processes/{pid}/imports", headers=h).json()
    assert [j["status"] for j in jobs] == ["failed"]
    assert "not found" in jobs[0]["error_message"]
    assert client.get(f"/processes/{pid}/map", headers=h).status_code == 409
