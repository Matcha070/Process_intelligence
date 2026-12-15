"""Map raw activity names to normalized names (e.g. "pick_done" -> "Picking")."""

from __future__ import annotations

import re

import pandas as pd

UNMAPPED_PREFIX = "UNMAPPED:"
_SEPARATORS = re.compile(r"[\s_\-]+")


def _key(name: str) -> str:
    """Loose match key: case and separators (space, _ , -) are ignored."""
    return _SEPARATORS.sub(" ", name.strip()).lower()


class ActivityNormalizer:
    """Exact match first, then a loose match that ignores case and separators.

    Names that match nothing become ``UNMAPPED:<raw name>`` (rule DQ-06), so no
    event is lost and the user can map them later.
    """

    def __init__(self, alias_map: dict[str, str]) -> None:
        self._exact = {raw.strip(): norm for raw, norm in alias_map.items()}
        self._loose: dict[str, str] = {}
        for raw, norm in self._exact.items():
            existing = self._loose.setdefault(_key(raw), norm)
            if existing != norm:
                raise ValueError(
                    f"ambiguous aliases: {raw!r} maps to both {existing!r} and {norm!r}"
                )

    def normalize_one(self, raw: str) -> str:
        name = raw.strip()
        if name in self._exact:
            return self._exact[name]
        return self._loose.get(_key(name), f"{UNMAPPED_PREFIX}{name}")

    def normalize(self, raw: pd.Series) -> pd.Series:
        lookup = {value: self.normalize_one(value) for value in raw.dropna().unique()}
        return raw.map(lookup)
