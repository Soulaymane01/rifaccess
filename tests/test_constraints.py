"""Unit tests for the shared Stage 05c constraint policy."""

from __future__ import annotations

import pandas as pd
import pytest

from rifaccess.constraints import apply_constraint_policy


def _frame(**overrides):
    base = {
        "site_id": ["S1"],
        "in_protected_area_osm": [0],
        "in_forest_osm": [0],
        "near_river_100m": [0],
        "near_river_200m": [0],
        "flood_zone_100yr_jrc": [0],
        "flood_zone_500yr_jrc": [0],
    }
    base.update({key: [value] for key, value in overrides.items()})
    return pd.DataFrame(base)


def test_default_policy_excludes_protected_and_flood_100():
    frame = pd.DataFrame({
        "site_id": ["safe", "park", "flood100", "flood500", "forest", "river"],
        "in_protected_area_osm": [0, 1, 0, 0, 0, 0],
        "in_forest_osm": [0, 0, 0, 0, 1, 0],
        "near_river_100m": [0, 0, 0, 0, 0, 1],
        "near_river_200m": [0, 0, 0, 0, 0, 1],
        "flood_zone_100yr_jrc": [0, 0, 1, 0, 0, 0],
        "flood_zone_500yr_jrc": [0, 0, 0, 1, 0, 0],
    })
    out = apply_constraint_policy(frame)
    assert out["eligible_for_r2"].tolist() == [1, 0, 0, 1, 1, 1]
    assert out["constraint_status"].tolist() == [
        "eligible",
        "excluded_protected_area",
        "excluded_flood_100yr",
        "flagged_flood_500yr",
        "flagged_forest",
        "flagged_near_river_100m",
    ]


def test_policy_can_relax_a_hard_exclusion():
    flood = _frame(flood_zone_100yr_jrc=1)
    out = apply_constraint_policy(flood, {"exclude_flood_100yr": False})
    assert out.loc[0, "eligible_for_r2"] == 1
    assert out.loc[0, "constraint_status"] == "flagged_flood_100yr"

    park = _frame(in_protected_area_osm=1)
    out = apply_constraint_policy(park, {"exclude_protected_area": False})
    assert out.loc[0, "eligible_for_r2"] == 1
    assert out.loc[0, "constraint_status"] == "flagged_protected_area"


def test_missing_flag_values_fail_loudly():
    frame = _frame()
    frame.loc[0, "flood_zone_100yr_jrc"] = None
    with pytest.raises(ValueError, match="flood_zone_100yr_jrc"):
        apply_constraint_policy(frame)


def test_missing_flag_column_fails_loudly():
    frame = _frame().drop(columns=["near_river_200m"])
    with pytest.raises(KeyError, match="near_river_200m"):
        apply_constraint_policy(frame)


def test_methodology_exposes_constraint_policy():
    from api.routers.meta import methodology

    response = methodology()
    assert response.constraints["exclude_protected_area"] is True
    assert response.constraints["exclude_flood_100yr"] is True
    assert response.constraints["exclude_flood_500yr"] is False
