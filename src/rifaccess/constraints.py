"""Stage 05c site-constraint policy, shared by pipelines and the API.

Stage 05c produces flags only. This module turns those flags into the R2
eligibility decision and a human-readable status, using the policy in
``config/parameters.yml``. Keeping the logic in one place prevents the
pipeline and the live solver from drifting apart.

Hard exclusions (default): protected areas and the JRC 100-year flood zone.
Forest, river proximity and the 500-year flood zone are warnings.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FLAG_COLUMNS = (
    "in_protected_area_osm",
    "in_forest_osm",
    "near_river_100m",
    "near_river_200m",
    "flood_zone_100yr_jrc",
    "flood_zone_500yr_jrc",
)

DEFAULT_POLICY = {
    "exclude_protected_area": True,
    "exclude_flood_100yr": True,
    "exclude_flood_500yr": False,
    "exclude_forest": False,
    "river_buffer_warning_m": 100,
}


def apply_constraint_policy(
    df: pd.DataFrame,
    policy: dict | None = None,
) -> pd.DataFrame:
    """Return a copy of *df* with ``eligible_for_r2`` and ``constraint_status``.

    Parameters
    ----------
    df
        Table with the Stage 05c flag columns, one row per candidate site.
    policy
        Overrides for ``DEFAULT_POLICY``. Missing keys use the defaults.

    Raises
    ------
    KeyError
        If a flag column is absent.
    ValueError
        If a flag column contains missing values. Missing flood data must not be
        silently treated as "safe"; rerun Stage 05c with the required rasters.
    """
    out = df.copy()
    merged = {**DEFAULT_POLICY, **(policy or {})}

    missing = [col for col in FLAG_COLUMNS if col not in out.columns]
    if missing:
        raise KeyError(f"Missing Stage 05c constraint columns: {missing}")

    for col in FLAG_COLUMNS:
        values = pd.to_numeric(out[col], errors="coerce")
        if values.isna().any():
            count = int(values.isna().sum())
            raise ValueError(
                f"Constraint column '{col}' has {count} missing value(s). "
                "Rerun pipelines/05c_constraints_and_official_schools.py with "
                "the protected-area, forest, river and JRC flood layers present."
            )
        out[col] = values.astype(int)

    exclude_protected = bool(merged["exclude_protected_area"])
    exclude_flood_100 = bool(merged["exclude_flood_100yr"])
    exclude_flood_500 = bool(merged["exclude_flood_500yr"])
    exclude_forest = bool(merged["exclude_forest"])
    river_buffer = int(merged["river_buffer_warning_m"])
    river_col = "near_river_100m" if river_buffer <= 100 else "near_river_200m"

    out["eligible_for_r2"] = (
        ((out["in_protected_area_osm"] == 0) if exclude_protected else True)
        & ((out["flood_zone_100yr_jrc"] == 0) if exclude_flood_100 else True)
        & ((out["flood_zone_500yr_jrc"] == 0) if exclude_flood_500 else True)
        & ((out["in_forest_osm"] == 0) if exclude_forest else True)
    ).astype(int)

    conditions: list[pd.Series] = []
    labels: list[str] = []
    if exclude_protected:
        conditions.append(out["in_protected_area_osm"] == 1)
        labels.append("excluded_protected_area")
    if exclude_flood_100:
        conditions.append(out["flood_zone_100yr_jrc"] == 1)
        labels.append("excluded_flood_100yr")
    if exclude_flood_500:
        conditions.append(out["flood_zone_500yr_jrc"] == 1)
        labels.append("excluded_flood_500yr")
    if exclude_forest:
        conditions.append(out["in_forest_osm"] == 1)
        labels.append("excluded_forest")

    # Warnings, in a stable priority order. A site excluded above keeps its
    # exclusion status because np.select returns the first matching condition.
    if not exclude_protected:
        conditions.append(out["in_protected_area_osm"] == 1)
        labels.append("flagged_protected_area")
    if not exclude_flood_100:
        conditions.append(out["flood_zone_100yr_jrc"] == 1)
        labels.append("flagged_flood_100yr")
    if not exclude_forest:
        conditions.append(out["in_forest_osm"] == 1)
        labels.append("flagged_forest")
    if not exclude_flood_500:
        conditions.append(out["flood_zone_500yr_jrc"] == 1)
        labels.append("flagged_flood_500yr")
    conditions.append(out[river_col] == 1)
    labels.append(f"flagged_near_river_{river_buffer}m")

    out["constraint_status"] = np.select(conditions, labels, default="eligible")
    return out
