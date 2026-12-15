"""Phase 5 simulation endpoints end to end on the SIMULATED sample (needs TEST_DATABASE_URL)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.api.test_analytics_api import _loaded
from tests.api.test_api import _org, client  # noqa: F401

WH_B = {"warehouse_id": "WH-B"}
FASTER_PACKING = {
    "type": "waiting_time",
    "activity": "Packing",
    "segment": WH_B,
    "factor": 0.5,
}


def test_model_and_sensitivity(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    m = client.get(f"/processes/{pid}/simulation/model", headers=h).json()
    pools = {(p["activity"], p["partition"]): p["capacity"] for p in m["resource_pools"]}
    assert pools[("Packing", "WH-B")] == 4 and pools[("Picking", "WH-A")] == 5
    assert m["segments"]["warehouse_id"] == ["WH-A", "WH-B", "WH-C"]
    assert m["n_cases"] == 200

    s = client.get(f"/processes/{pid}/simulations/sensitivity?replications=5", headers=h)
    assert s.status_code == 200, s.text
    assert s.json()["value"]["is_estimate"] is True


def test_create_list_get_simulation(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    r = client.post(
        f"/processes/{pid}/simulations",
        json={"name": "WH-B รอแพ็กลดครึ่ง", "changes": [FASTER_PACKING], "replications": 10},
        headers=h,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    res = body["result"]
    assert res["value"]["baseline_validation"]["within_tolerance"]
    assert any("ESTIMATES" in a for a in res["assumptions"])
    alt = res["value"]["scenarios"][1]
    assert alt["vs_baseline"]["kpi:packing_wait"]["diff"] < 0

    listed = client.get(f"/processes/{pid}/simulations", headers=h).json()
    assert [x["scenario_id"] for x in listed] == [body["scenario_id"]]
    one = client.get(f"/processes/{pid}/simulations/{body['scenario_id']}", headers=h)
    assert one.json()["changes"][0]["factor"] == 0.5

    # another organization sees nothing (rule R3)
    other = _org(client, "Org B")
    assert client.get(f"/processes/{pid}/simulations", headers=other).json() == []
    assert (
        client.get(f"/processes/{pid}/simulations/{body['scenario_id']}", headers=other).status_code
        == 404
    )


def test_compare_and_bad_scenarios(client: TestClient) -> None:  # noqa: F811
    h, pid = _loaded(client)
    r = client.post(
        f"/processes/{pid}/simulations/compare",
        json={
            "replications": 5,
            "scenarios": [
                {"name": "packers +2", "changes": [{"type": "capacity", "activity": "Packing",
                                                     "segment": WH_B, "capacity_delta": 2}]},
                {"name": "faster", "changes": [FASTER_PACKING]},
            ],
        },
        headers=h,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert [s["name"] for s in r.json()["value"]["scenarios"]] == [
        "baseline",
        "packers +2",
        "faster",
    ]
    assert client.get(f"/processes/{pid}/simulations", headers=h).json() == []  # not saved

    bad = client.post(
        f"/processes/{pid}/simulations",
        json={"name": "x", "changes": [{"type": "capacity", "activity": "Delivered",
                                         "capacity_delta": 1}]},
        headers=h,
    )  # fmt: skip
    assert bad.status_code == 422 and "no resource pool" in bad.text
    schema = client.post(
        f"/processes/{pid}/simulations",
        json={"name": "x", "changes": [{"type": "arrival_rate"}]},
        headers=h,
    )
    assert schema.status_code == 422
