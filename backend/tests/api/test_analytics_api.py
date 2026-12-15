"""Phase 3 endpoints end to end on the SIMULATED sample (needs TEST_DATABASE_URL)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.api.test_api import SAMPLE, _org, _process, _upload, client  # noqa: F401


def _loaded(client: TestClient):  # noqa: F811
    h = _org(client, "Org A")
    pid = _process(client, h)
    assert _upload(client, h, pid, SAMPLE.read_bytes()).status_code == 201
    return h, pid


def test_kpis_dashboard(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    r = client.get(f"/processes/{pid}/kpis?group_by=warehouse_id&trend=week", headers=h)
    assert r.status_code == 200, r.text
    by_id = {k["value"]["kpi_id"]: k for k in r.json()}
    assert set(by_id) >= {"e2e_cycle_time", "on_time_delivery", "packing_wait"}
    wait = by_id["packing_wait"]["value"]
    assert wait["unit"] == "minutes"
    assert wait["segments"][0]["segment"] == "WH-B"
    assert "2026-11-09" in {t["period_start"] for t in wait["trend"]}  # Bangkok weeks
    assert by_id["e2e_cycle_time"]["value"]["status"] == "on_target"
    one = client.get(f"/processes/{pid}/kpis/failed_delivery_rate?group_by=shipping_provider",
                     headers=h).json()  # fmt: skip
    assert one["value"]["segments"][0]["segment"] == "CARRIER-C"
    assert client.get(f"/processes/{pid}/kpis/nope", headers=h).status_code == 404


def test_period_filter(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    r = client.get(
        f"/processes/{pid}/kpis/cancellation_rate?start=2026-11-08T17:00:00Z"
        "&end=2026-11-15T17:00:00Z",
        headers=h,
    ).json()
    assert 0 < r["n_cases"] < 200
    assert r["filters"]["case_start_from"].startswith("2026-11-08T17:00")
    empty = client.get(f"/processes/{pid}/anomalies?start=2030-01-01T00:00:00Z", headers=h)
    assert empty.status_code == 409


def test_bottlenecks_anomalies_conformance(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    b = client.get(f"/processes/{pid}/bottlenecks?segment_by=warehouse_id", headers=h).json()
    assert b["value"]["transitions"][0]["segments"]
    spots = [(s["target"], s["segment"]) for s in b["value"]["segment_hotspots"][:3]]
    assert ("Packing", "WH-B") in spots

    a = client.get(f"/processes/{pid}/anomalies", headers=h).json()
    assert {"ORD-00014", "ORD-00026", "ORD-00041", "ORD-00085"} <= set(
        a["value"]["affected_case_ids"]
    )
    only_loops = client.get(f"/processes/{pid}/anomalies?method=loops", headers=h).json()
    assert set(only_loops["value"]["by_type"]) == {"repeated_activity"}

    c = client.get(f"/processes/{pid}/conformance", headers=h).json()
    rules = {r["rule_id"]: r for r in c["value"]["rules"]}
    assert {"ORD-00112", "ORD-00156"} <= set(rules["pay_before_ship"]["case_ids"])
    assert 0 < c["value"]["reference_model"]["conformance_rate"] < 1

    case = client.get(f"/processes/{pid}/cases/ORD-00112", headers=h).json()
    acts = [e["activity"] for e in case["events"]]
    assert acts.index("Handed to Carrier") < acts.index("Payment Confirmed")
    assert case["attributes"]["warehouse_id"]


def test_other_org_cannot_read_analytics(client: TestClient) -> None:  # noqa: F811
    _, pid = _loaded(client)
    b = _org(client, "Org B")
    for path in ("kpis", "bottlenecks", "anomalies", "conformance", "cases/ORD-00001"):
        assert client.get(f"/processes/{pid}/{path}", headers=b).status_code == 404
