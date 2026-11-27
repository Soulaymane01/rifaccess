"""End-to-end unit test for the live R2 solver without a PostGIS server."""

from __future__ import annotations

import pandas as pd
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("ortools")

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from api.routers.scenarios import run_mclp_solve  # noqa: E402
from api.schemas.scenario import SolveRequest  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR  # noqa: E402


def _demand_frame() -> pd.DataFrame:
    villages = pd.read_csv(
        OUTPUT_DIR / "handoff" / "r1_villages.csv",
        dtype={"douar_code": str, "commune_code": str},
    )
    return villages[[
        "douar_code",
        "commune_code",
        "population",
        "vulnerability_pct",
        "time_health_winter_min",
        "equity_intersection",
    ]].copy()


def test_live_solver_uses_eligible_sites_and_exposes_constraints():
    matrix_path = INTERIM_DIR / "chefchaouen_site_douar_times.parquet"
    if not matrix_path.exists():
        pytest.skip(
            "Stage 05 travel-time matrix not available on this machine (gitignored). "
            "Per D-017 no Euclidean substitution is allowed; skip instead."
        )
    engine = create_engine("sqlite://")
    _demand_frame().to_sql("r1_villages", engine, index=False)

    request = SolveRequest(
        budget_mad=8_000_000,
        threshold_min=60,
        objective="balanced",
        time_limit_s=10,
    )
    with Session(engine) as db:
        result = run_mclp_solve(request, db)

    assert result.status in ("OPTIMAL", "FEASIBLE")
    assert result.sites_selected == 2
    assert result.equity_group == "vulnerability_intersection_eari"
    assert result.coverage_gain_pp > 0

    for site in result.sites:
        props = site.properties
        assert props.constraint_status not in (
            "excluded_protected_area",
            "excluded_flood_100yr",
        )
        assert props.in_protected_area_osm == 0
        assert props.flood_zone_100yr_jrc == 0

    # The live solver must reproduce the precomputed base plan when given the
    # same demand, matrix, budget, objective and threshold (D-017).
    plans = pd.read_csv(OUTPUT_DIR / "handoff" / "r2_plans.csv")
    base = plans[
        (plans["budget_mad"] == 8_000_000)
        & (plans["threshold_min"] == 60)
        & (plans["objective"] == "balanced")
    ].iloc[0]
    assert abs(result.coverage_gain_pp - base["coverage_gain_pp"]) < 0.01
    assert result.sites_selected == int(base["sites_selected"])
