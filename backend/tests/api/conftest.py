"""Skip every test that needs the database (the ``client`` fixture) when
TEST_DATABASE_URL is not set, also in modules that import that fixture from
test_api.py (its module-level skip mark does not travel with the import)."""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if os.environ.get("TEST_DATABASE_URL"):
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL not set")
    for item in items:
        if "client" in getattr(item, "fixturenames", ()):
            item.add_marker(skip)
