"""Tests for HCP primary-age allocation."""

from __future__ import annotations

import pandas as pd
import pytest

from rifaccess.demographics import allocate_primary_age, load_primary_age_by_commune


def test_allocate_primary_age_matches_commune_total():
    demand = pd.DataFrame({
        "douar_code": ["A", "B", "C"],
        "commune_code": ["1", "1", "2"],
        "population": [100.0, 300.0, 200.0],
        "share_under_15": [30.0, 30.0, 25.0],
    })
    primary = pd.DataFrame({
        "commune_code": ["1", "2"],
        "pop_7_12": [120.0, 60.0],
        "enrollment_6_11_pct": [95.0, 96.0],
    })
    out = allocate_primary_age(demand, primary)
    sums = out.groupby("commune_code")["primary_age_population"].sum()
    assert sums.loc["1"] == pytest.approx(120.0)
    assert sums.loc["2"] == pytest.approx(60.0)
    assert out["primary_age_population"].sum() == pytest.approx(180.0)
    assert out.loc[out["douar_code"] == "A", "primary_age_population"].iloc[0] == pytest.approx(30.0)


def test_missing_commune_primary_age_fails_loudly():
    demand = pd.DataFrame({
        "douar_code": ["A"],
        "commune_code": ["9"],
        "population": [100.0],
        "share_under_15": [30.0],
    })
    primary = pd.DataFrame({
        "commune_code": ["1"],
        "pop_7_12": [120.0],
        "enrollment_6_11_pct": [95.0],
    })
    with pytest.raises(ValueError, match="No HCP 7-12 population"):
        allocate_primary_age(demand, primary)


def test_real_hcp_chefchaouen_primary_age_total():
    parquet_path = "data/interim/douars_access_chefchaouen.parquet"
    if not __import__("os").path.exists(parquet_path):
        pytest.skip("Interim parquet not available on this machine (gitignored)")
    demand = pd.read_parquet(
        "data/interim/douars_access_chefchaouen.parquet"
    )
    demand["commune_code"] = demand["commune_code"].astype(str)
    primary = load_primary_age_by_commune(set(demand["commune_code"]))
    out = allocate_primary_age(demand, primary)
    assert len(out) == 792
    assert out["primary_age_population"].sum() == pytest.approx(47210.0)
    assert primary["pop_7_12"].sum() == pytest.approx(47210.0)
