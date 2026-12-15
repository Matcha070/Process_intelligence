"""Create a demo organization holding both SIMULATED sample processes.

Goes through the real HTTP API in-process (same validation, import pipeline and
row-level security as an upload from the web app), so it needs only
DATABASE_URL. Safe to run on every start: it does nothing if the demo
organization already exists.

    DATABASE_URL=... python scripts/seed_demo.py

The Docker image runs it at start-up when UPI_SEED_DEMO=1.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import create_app  # noqa: E402
from api.settings import Settings  # noqa: E402

DEMO_ORG = "Demo (ข้อมูลจำลอง)"
SAMPLES = [
    ("ecommerce/order_to_delivery", REPO_ROOT / "datasets" / "ecommerce" / "orders_events.csv"),
    ("banking/loan_approval", REPO_ROOT / "datasets" / "banking" / "loan_events.csv"),
]


def seed(client: TestClient) -> bool:
    """Returns False when the demo organization was already there."""
    orgs = client.get("/dev/organizations")
    orgs.raise_for_status()
    if any(o["name"] == DEMO_ORG for o in orgs.json()):
        return False
    r = client.post("/dev/organizations", json={"name": DEMO_ORG})
    r.raise_for_status()
    h = {"X-Organization-Id": r.json()["id"]}
    for template, csv_path in SAMPLES:
        p = client.post("/processes", json={"template_id": template}, headers=h)
        p.raise_for_status()
        job = client.post(
            f"/processes/{p.json()['id']}/imports",
            files={"file": (csv_path.name, csv_path.read_bytes(), "text/csv")},
            headers=h,
        )
        job.raise_for_status()
        print(f"seeded {template}: {job.json()['rows_imported']} events", file=sys.stderr)
    return True


def main() -> int:
    env = Settings.from_env()
    settings = Settings(database_url=env.database_url, auth_mode="dev")
    with TestClient(create_app(settings)) as client:
        created = seed(client)
    if not created:
        print(f"demo organization {DEMO_ORG!r} already exists; nothing to do", file=sys.stderr)
    return 0


if __name__ == "__main__":
    os.environ.setdefault("UPI_AUTH_MODE", "dev")
    raise SystemExit(main())
