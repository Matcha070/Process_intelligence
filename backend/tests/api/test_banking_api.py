"""Second domain end to end through the HTTP API: create a Loan Approval process
from the banking template, upload the SIMULATED loan log, and read the same
analytics endpoints the e-commerce domain uses. No banking-specific code path.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from tests.api.test_api import _org, _upload, client  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[3]
LOANS = REPO_ROOT / "datasets" / "banking" / "loan_events.csv"
GT = json.loads((REPO_ROOT / "datasets" / "banking" / "ground_truth.json").read_text("utf-8"))
TEMPLATE = "banking/loan_approval"


def test_banking_template_listed(client: TestClient) -> None:  # noqa: F811
    ids = [t["id"] for t in client.get("/domain-templates").json()]
    assert TEMPLATE in ids


def test_banking_import_and_analytics(client: TestClient) -> None:  # noqa: F811
    h = _org(client, "Bank Org")
    r = client.post("/processes", json={"template_id": TEMPLATE}, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]

    job = _upload(client, h, pid, LOANS.read_bytes()).json()
    assert job["status"] == "completed", job
    dq = job["data_quality_summary"]
    assert dq["total_rows"] == GT["n_events"]
    assert dq["total_cases"] == GT["n_cases"]
    assert dq["metrics"]["mapping_coverage"] == 1.0

    kpis = {k["value"]["kpi_id"]: k for k in client.get(f"/processes/{pid}/kpis", headers=h).json()}
    assert set(kpis) == {
        "processing_time",
        "approval_sla",
        "rejection_rate",
        "manual_review_rate",
        "manual_review_time",
        "rework_rate",
    }

    rework = client.get(f"/processes/{pid}/kpis/rework_rate?group_by=channel", headers=h).json()
    assert rework["value"]["segments"][0]["segment"] == "online"  # GT-B3

    c = client.get(f"/processes/{pid}/conformance", headers=h).json()
    rules = {x["rule_id"]: x for x in c["value"]["rules"]}
    assert set(rules["four_eyes"]["case_ids"]) == set(GT["problems"]["GT-B2"]["case_ids"])

    b = client.get(f"/processes/{pid}/bottlenecks?segment_by=branch", headers=h).json()
    spots = [(s["target"], s["segment"]) for s in b["value"]["segment_hotspots"][:3]]
    assert ("Manual Review", "BR-07") in spots  # GT-B1
