"""Phase 1 Definition of Done: the generated sample CSV inserts into the migrated DB.

Needs TEST_DATABASE_URL (a throwaway DB, see test_migrations.py); skipped otherwise.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL not set")

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG = REPO_ROOT / "backend" / "domain_config" / "ecommerce" / "order_to_delivery.yaml"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_generated_csv_loads_into_core_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _script("generate_ecommerce_data")
    loader = _script("load_events_to_db")
    assert gen.main(["--cases", "200", "--out", str(tmp_path)]) == 0

    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    engine = create_engine(TEST_DB_URL)
    try:
        config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        events, case_attrs = loader.read_events(tmp_path / gen.CSV_NAME, config)
        with Session(engine) as session, session.begin():
            counts = loader.load(session, events, case_attrs, config, "Test Org")
        assert counts["cases"] == 200
        assert counts["events"] == len(events)

        with engine.connect() as conn:
            n_events = conn.execute(text("SELECT count(*) FROM events")).scalar_one()
            wh_b_cases = conn.execute(
                text("SELECT count(*) FROM cases WHERE attributes->>'warehouse_id' = 'WH-B'")
            ).scalar_one()
            first_ts = conn.execute(
                text("SELECT min(timestamp) AT TIME ZONE 'UTC' FROM events")
            ).scalar_one()
        assert n_events == len(events)
        assert wh_b_cases > 0
        # first order is placed 2026-10-01 local time (UTC+7) and stored in UTC
        assert first_ts.date().isoformat() == "2026-10-01"
    finally:
        engine.dispose()
        command.downgrade(cfg, "base")
