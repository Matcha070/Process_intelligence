"""Column names of the standard (normalized) event-log DataFrame.

Every analysis function in ``core`` takes a DataFrame with these columns, so it
never needs to know the source system or the domain (rule R1).
"""

CASE_ID = "case_id"
ACTIVITY = "activity"
ACTIVITY_RAW = "activity_raw"
TIMESTAMP = "timestamp"
END_TIME = "event_end_time"
RESOURCE = "resource"
SOURCE_RECORD_ID = "source_record_id"
SOURCE_ROW = "source_row"  # 1-based data row number in the uploaded file (header excluded)
DQ_FLAGS = "dq_flags"

STANDARD_COLUMNS = (
    CASE_ID,
    ACTIVITY_RAW,
    TIMESTAMP,
    END_TIME,
    RESOURCE,
    SOURCE_RECORD_ID,
    SOURCE_ROW,
)
