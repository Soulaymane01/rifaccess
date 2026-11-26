"""Unit tests for the school scenario router that do not require PostGIS."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from api.routers.school_scenarios import get_school_scenario, list_school_scenarios  # noqa: E402


def _plan_row():
    return SimpleNamespace(
        plan_id="balanced_4M_30min",
        objective="balanced",
        demand_confidence="all",
        equity_group="primary_age_intersection_school_eari",
        display_name="Balanced",
        budget_mad=4_000_000.0,
        threshold_min=30,
        sites_selected=2,
        cost_used_mad=4_000_000.0,
        coverage_before_pct=42.52,
        coverage_after_pct=48.55,
        coverage_gain_pp=6.03,
        children_reached=6365.38,
        people_reached=19677.0,
        cost_per_child_mad=628.4,
        uncovered_children_before=60684,
        uncovered_children_after=54319,
        most_vulnerable_before_pct=40.88,
        most_vulnerable_after_pct=52.83,
        vulnerable_children_newly_covered=2689,
        mean_time_before_min=44.2,
        mean_time_after_min=43.1,
        selected_site_ids="M2-0121;M2-0169",
        selected_communes="Bni Darkoul;Bni Salah",
        status="OPTIMAL",
        province="Chefchaouen",
    )


def _site_row():
    return SimpleNamespace(
        plan_id="balanced_4M_30min",
        site_id="M2-0121",
        commune_code="11510503",
        commune_name_fr="Bni Darkoul",
        school_suitability=0.000099,
        dist_nearest_primary_school_km=10.13,
        cost_mad=2_000_000.0,
        constraint_status="eligible",
        in_protected_area_osm=0,
        in_forest_osm=0,
        flood_zone_100yr_jrc=0,
        flood_zone_500yr_jrc=0,
        dist_river_m=3420.5,
        province="Chefchaouen",
        lon=-5.107923,
        lat=35.006167,
        geom_json='{"type":"Point","coordinates":[-5.107923,35.006167]}',
    )


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class _FakeDB:
    def execute(self, query, params=None):
        sql = str(query)
        return _Result([_plan_row()] if "school_plans" in sql else [_site_row()])


def test_school_scenario_list_without_db():
    response = list_school_scenarios(None, None, None, None, None, _FakeDB())
    assert response.total_count == 1
    assert response.plans[0].plan_id == "balanced_4M_30min"
    assert response.plans[0].children_reached == 6365.38
    assert response.plans[0].equity_group == "primary_age_intersection_school_eari"


def test_school_scenario_detail_geometry_without_db():
    detail = get_school_scenario("balanced_4M_30min", _FakeDB())
    assert detail.plan_id == "balanced_4M_30min"
    assert len(detail.sites) == 1
    assert detail.sites[0].geometry.coordinates == [-5.107923, 35.006167]
    assert detail.sites[0].properties.cost_mad == 2_000_000.0
    assert detail.sites[0].properties.constraint_status == "eligible"


def test_live_solver_candidates_respect_constraints():
    from api.routers.scenarios import _load_candidate_sites

    sites = _load_candidate_sites()
    assert len(sites) > 0
    assert "eligible_for_r2" in sites.columns
    assert (sites["eligible_for_r2"] == 1).all()
    assert not sites["constraint_status"].isin(
        ["excluded_protected_area", "excluded_flood_100yr"]
    ).any()
