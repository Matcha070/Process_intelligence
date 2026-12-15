"""Turn a raw table into the standard event-log columns using a field mapping."""

from __future__ import annotations

import pandas as pd

from core import event_log as el
from core.config.domain_config import FieldMappingConfig


class MappingError(ValueError):
    """The mapping points at columns that the source does not have."""


def apply_field_mapping(
    raw: pd.DataFrame,
    mapping: FieldMappingConfig,
    case_attribute_columns: list[str] | None = None,
) -> pd.DataFrame:
    """Return a new DataFrame with the standard columns plus the case attributes.

    Values stay as raw strings here; parsing and validation happen in data_quality.
    Case attribute columns missing from the source are skipped silently, because a
    config may list more attributes than one particular export carries.
    """
    wanted = {
        el.CASE_ID: mapping.case_id,
        el.ACTIVITY_RAW: mapping.activity,
        el.TIMESTAMP: mapping.timestamp,
        el.END_TIME: mapping.event_end_time,
        el.RESOURCE: mapping.resource_id,
        el.SOURCE_RECORD_ID: mapping.source_record_id,
    }
    missing = sorted({col for col in wanted.values() if col and col not in raw.columns})
    if missing:
        raise MappingError(f"columns not found in file: {missing}")

    out = pd.DataFrame(index=raw.index)
    for target, source in wanted.items():
        out[target] = raw[source] if source else None
    out[el.SOURCE_ROW] = range(1, len(raw) + 1)

    for name in case_attribute_columns or []:
        if name in el.STANDARD_COLUMNS:
            raise MappingError(f"case attribute {name!r} clashes with a standard column")
        if name in raw.columns:
            out[name] = raw[name]
    return out.reset_index(drop=True)
