"""Migration tests against a real PostgreSQL.

Set TEST_DATABASE_URL to an empty, throwaway database, for example
postgresql+psycopg://upi:upi@localhost:5432/upi_test. The tests run
``alembic downgrade base`` on it, so never point it at real data.
Skipped when TEST_DATABASE_URL is not set.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL not set")

REPO_ROOT = Path(__file__).resolve().parents[3]
CORE_TABLES = {"organizations", "processes", "activities", "cases", "events"}


def _alembic_config(monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    return Config(str(REPO_ROOT / "alembic.ini"))


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    cfg = _alembic_config(monkeypatch)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    eng = create_engine(TEST_DB_URL)
    yield eng
    eng.dispose()
    command.downgrade(cfg, "base")


def _seed(conn) -> dict[str, uuid.UUID]:
    org = conn.execute(
        text("INSERT INTO organizations (name) VALUES ('Org A') RETURNING id")
    )
    org_id = org.scalar_one()
    proc_id = conn.execute(
        text(
            "INSERT INTO processes (organization_id, name) VALUES (:o, 'P') RETURNING id"
        ),
        {"o": org_id},
    ).scalar_one()
    act_id = conn.execute(
        text(
            "INSERT INTO activities (process_id, normalized_name) VALUES (:p, 'A') RETURNING id"
        ),
        {"p": proc_id},
    ).scalar_one()
    case_id = conn.execute(
        text(
            "INSERT INTO cases (organization_id, process_id, external_case_id) "
            "VALUES (:o, :p, 'CASE-001') RETURNING id"
        ),
        {"o": org_id, "p": proc_id},
    ).scalar_one()
    return {"org": org_id, "proc": proc_id, "act": act_id, "case": case_id}


def _insert_event(
    conn, ids: dict[str, uuid.UUID], ts: str, end: str | None = None, **extra
):
    conn.execute(
        text(
            "INSERT INTO events (organization_id, process_id, case_id, activity_id, "
            "timestamp, event_end_time, lifecycle) VALUES (:o, :p, :c, :a, :ts, :end, :lc)"
        ),
        {
            "o": ids["org"],
            "p": ids["proc"],
            "c": ids["case"],
            "a": ids["act"],
            "ts": ts,
            "end": end,
            "lc": extra.get("lifecycle"),
        },
    )


def test_upgrade_creates_core_tables_and_indexes(engine: Engine) -> None:
    insp = inspect(engine)
    assert CORE_TABLES <= set(insp.get_table_names())
    index_names = {ix["name"] for ix in insp.get_indexes("events")}
    assert {
        "ix_events_org_process_case_timestamp",
        "ix_events_activity_id",
    } <= index_names
    ts_col = next(c for c in insp.get_columns("events") if c["name"] == "timestamp")
    assert ts_col["type"].timezone is True


def test_valid_event_round_trips_as_utc(engine: Engine) -> None:
    with engine.begin() as conn:
        ids = _seed(conn)
        _insert_event(
            conn, ids, "2026-12-10T17:30:00+07:00", "2026-12-10T18:00:00+07:00"
        )
        conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
        ts = conn.execute(text("SELECT timestamp FROM events")).scalar_one()
    assert ts.isoformat() == "2026-12-10T10:30:00+00:00"


def test_end_before_start_is_rejected(engine: Engine) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_events_end_not_before_start"),
        engine.begin() as conn,
    ):
        ids = _seed(conn)
        _insert_event(conn, ids, "2026-12-10T10:00:00Z", "2026-12-10T09:00:00Z")


def test_invalid_lifecycle_is_rejected(engine: Engine) -> None:
    with (
        pytest.raises(IntegrityError, match="ck_events_lifecycle_valid"),
        engine.begin() as conn,
    ):
        ids = _seed(conn)
        _insert_event(conn, ids, "2026-12-10T10:00:00Z", lifecycle="paused")


def test_duplicate_external_case_id_is_rejected(engine: Engine) -> None:
    with (
        pytest.raises(IntegrityError, match="uq_cases_org_process_external_case_id"),
        engine.begin() as conn,
    ):
        ids = _seed(conn)
        conn.execute(
            text(
                "INSERT INTO cases (organization_id, process_id, external_case_id) "
                "VALUES (:o, :p, 'CASE-001')"
            ),
            {"o": ids["org"], "p": ids["proc"]},
        )


def test_row_level_security_isolates_tenants(engine: Engine) -> None:
    role = "upi_rls_test_app"
    with engine.begin() as conn:
        ids = _seed(conn)
        _insert_event(conn, ids, "2026-12-10T10:00:00Z")
        conn.execute(text(f"DROP ROLE IF EXISTS {role}"))
        conn.execute(text(f"CREATE ROLE {role} NOLOGIN"))
        conn.execute(
            text(f"GRANT SELECT, INSERT ON processes, cases, events TO {role}")
        )
    try:
        with engine.begin() as conn:
            conn.execute(text(f"SET LOCAL ROLE {role}"))
            assert conn.execute(text("SELECT count(*) FROM events")).scalar_one() == 0
            conn.execute(text(f"SET LOCAL app.current_org_id = '{ids['org']}'"))
            assert conn.execute(text("SELECT count(*) FROM events")).scalar_one() == 1
            other = uuid.uuid4()
            conn.execute(text(f"SET LOCAL app.current_org_id = '{other}'"))
            assert conn.execute(text("SELECT count(*) FROM cases")).scalar_one() == 0
    finally:
        with engine.begin() as conn:
            conn.execute(text(f"DROP OWNED BY {role}"))
            conn.execute(text(f"DROP ROLE {role}"))


def test_downgrade_removes_core_tables(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.downgrade(_alembic_config(monkeypatch), "base")
    assert not CORE_TABLES & set(inspect(engine).get_table_names())
