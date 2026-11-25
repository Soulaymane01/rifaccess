"""Normalization helpers for administrative codes.

Douar codes are 13-digit strings and must never be parsed as numbers: leading
zeros are significant, and CSVs can turn them into floats (``...001.0``).
"""

from __future__ import annotations

import pandas as pd


def normalize_douar_code(values) -> pd.Series:
    """Return 13-digit zero-padded douar codes as a pandas string Series.

    Handles ints, floats rendered as strings (``1510303201001.0``), surrounding
    whitespace, and missing values. Commune codes are deliberately not padded:
    they have 7 or 8 digits depending on the level.
    """
    s = pd.Series(values, dtype="string").str.strip()
    s = s.str.split(".").str[0]
    s = s.replace({"": pd.NA, "nan": pd.NA, "None": pd.NA, "<NA>": pd.NA})
    return s.str.zfill(13)
