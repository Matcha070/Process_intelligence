from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from core.event_schema import Event

BANGKOK = timezone(timedelta(hours=7))


def make_event(**overrides):
    data = {
        "case_id": "CASE-001",
        "activity": "Step A",
        "timestamp": datetime(2026, 12, 10, 10, 30, tzinfo=UTC),
    }
    data.update(overrides)
    return Event(**data)


def test_minimal_event_is_valid():
    event = make_event()
    assert event.case_id == "CASE-001"
    assert event.attributes == {}


def test_full_event_from_json():
    event = Event.model_validate_json(
        """{
        "event_id": "EVT-001",
        "organization_id": "ORG-001",
        "process_id": "PROC-001",
        "case_id": "CASE-001",
        "activity": "Step A",
        "timestamp": "2026-12-10T10:30:00Z",
        "event_end_time": "2026-12-10T10:45:00Z",
        "lifecycle": "complete",
        "resource_id": "R-1",
        "resource_type": "system",
        "attributes": {"amount": 2500}
        }"""
    )
    assert event.event_end_time - event.timestamp == timedelta(minutes=15)
    assert event.attributes["amount"] == 2500


@pytest.mark.parametrize("field", ["case_id", "activity"])
@pytest.mark.parametrize("value", ["", "   "])
def test_required_strings_must_not_be_empty(field, value):
    with pytest.raises(ValidationError):
        make_event(**{field: value})


@pytest.mark.parametrize("field", ["case_id", "activity", "timestamp"])
def test_required_fields_missing(field):
    data = {"case_id": "C", "activity": "A", "timestamp": datetime(2026, 1, 1, tzinfo=UTC)}
    del data[field]
    with pytest.raises(ValidationError):
        Event(**data)


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValidationError, match="timezone"):
        make_event(timestamp=datetime(2026, 12, 10, 10, 30))


def test_naive_end_time_is_rejected():
    with pytest.raises(ValidationError, match="timezone"):
        make_event(event_end_time=datetime(2026, 12, 10, 11, 0))


def test_timestamps_are_converted_to_utc():
    event = make_event(
        timestamp=datetime(2026, 12, 10, 17, 30, tzinfo=BANGKOK),
        event_end_time=datetime(2026, 12, 10, 18, 0, tzinfo=BANGKOK),
    )
    assert event.timestamp == datetime(2026, 12, 10, 10, 30, tzinfo=UTC)
    assert event.timestamp.utcoffset() == timedelta(0)
    assert event.event_end_time.utcoffset() == timedelta(0)


def test_end_before_start_is_rejected():
    with pytest.raises(ValidationError, match="before timestamp"):
        make_event(event_end_time=datetime(2026, 12, 10, 10, 0, tzinfo=UTC))


def test_end_equal_to_start_is_allowed():
    ts = datetime(2026, 12, 10, 10, 30, tzinfo=UTC)
    assert make_event(timestamp=ts, event_end_time=ts).event_end_time == ts


def test_end_compared_after_timezone_conversion():
    # 17:20 Bangkok is 10:20 UTC, which is before a 10:30 UTC start.
    with pytest.raises(ValidationError):
        make_event(event_end_time=datetime(2026, 12, 10, 17, 20, tzinfo=BANGKOK))


def test_invalid_lifecycle_and_resource_type():
    with pytest.raises(ValidationError):
        make_event(lifecycle="paused")
    with pytest.raises(ValidationError):
        make_event(resource_type="robot")


def test_unknown_top_level_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_event(warehouse_id="W-1")


def test_attributes_default_is_not_shared():
    a, b = make_event(), make_event()
    a.attributes["x"] = 1
    assert b.attributes == {}
