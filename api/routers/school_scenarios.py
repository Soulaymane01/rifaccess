"""Router for primary-school R2 scenarios and selected sites."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import build_plan_lookup, canonical_province_or_raw, get_db, table_has_column
from api.schemas.douar import GeometryPoint
from api.schemas.school_scenario import (
    SchoolPlanDetail,
    SchoolPlanListResponse,
    SchoolPlanSummary,
    SchoolSiteFeature,
    SchoolSiteProperties,
)

router = APIRouter(prefix="/school-scenarios", tags=["School Scenarios (R2)"])

_PLAN_COLUMNS = """
    p.plan_id,
    p.objective,
    p.demand_confidence,
    p.equity_group,
    p.display_name,
    p.budget_mad,
    p.threshold_min,
    p.sites_selected,
    p.cost_used_mad,
    p.coverage_before_pct,
    p.coverage_after_pct,
    p.coverage_gain_pp,
    p.children_reached,
    p.people_reached,
    p.cost_per_child_mad,
    p.uncovered_children_before,
    p.uncovered_children_after,
    p.most_vulnerable_before_pct,
    p.most_vulnerable_after_pct,
    p.vulnerable_children_newly_covered,
    p.mean_time_before_min,
    p.mean_time_after_min,
    p.selected_site_ids,
    p.selected_communes,
    p.status,
    p.province
"""


def _plan_summary(row) -> SchoolPlanSummary:
    return SchoolPlanSummary(
        plan_id=row.plan_id,
        base_plan_id=getattr(row, "base_plan_id", None) or row.plan_id,
        objective=row.objective,
        demand_confidence=getattr(row, "demand_confidence", None),
        equity_group=getattr(row, "equity_group", None),
        display_name=row.display_name,
        budget_mad=row.budget_mad,
        threshold_min=row.threshold_min,
        sites_selected=row.sites_selected,
        cost_used_mad=row.cost_used_mad,
        coverage_before_pct=row.coverage_before_pct,
        coverage_after_pct=row.coverage_after_pct,
        coverage_gain_pp=row.coverage_gain_pp,
        children_reached=row.children_reached,
        people_reached=row.people_reached,
        cost_per_child_mad=row.cost_per_child_mad,
        uncovered_children_before=row.uncovered_children_before,
        uncovered_children_after=row.uncovered_children_after,
        most_vulnerable_before_pct=row.most_vulnerable_before_pct,
        most_vulnerable_after_pct=row.most_vulnerable_after_pct,
        vulnerable_children_newly_covered=row.vulnerable_children_newly_covered,
        mean_time_before_min=row.mean_time_before_min,
        mean_time_after_min=row.mean_time_after_min,
        selected_site_ids=row.selected_site_ids,
        selected_communes=row.selected_communes,
        status=row.status,
        province=row.province,
    )


@router.get("", response_model=SchoolPlanListResponse)
def list_school_scenarios(
    budget_mad: Optional[float] = Query(None, description="Filter by budget (2000000, 4000000, 6000000)"),
    threshold_min: Optional[int] = Query(None, description="Filter by threshold in minutes (15, 30, 45)"),
    objective: Optional[str] = Query(None, description="efficient | balanced | equity_first"),
    province: Optional[str] = Query(None, description="Filter by target province"),
    demand_confidence: Optional[str] = Query(None, description="Filter by demand universe: 'all' or 'high'"),
    db: Session = Depends(get_db),
) -> SchoolPlanListResponse:
    """List precomputed primary-school scenarios with child and equity metrics."""
    where_clauses = ["1=1"]
    params: dict = {}

    if budget_mad is not None:
        where_clauses.append("p.budget_mad = :budget_mad")
        params["budget_mad"] = budget_mad
    if threshold_min is not None:
        where_clauses.append("p.threshold_min = :threshold_min")
        params["threshold_min"] = threshold_min
    if objective:
        where_clauses.append("LOWER(p.objective) = LOWER(:objective)")
        params["objective"] = objective
    if province:
        where_clauses.append("LOWER(p.province) = LOWER(:province)")
        params["province"] = canonical_province_or_raw(province)
    if demand_confidence:
        where_clauses.append("LOWER(p.demand_confidence) = LOWER(:demand_confidence)")
        params["demand_confidence"] = demand_confidence

    where_sql = " AND ".join(where_clauses)
    has_base = table_has_column(db, "school_plans", "base_plan_id")
    base_col = "p.base_plan_id," if has_base else ""
    query = text(f"""
        SELECT {base_col} {_PLAN_COLUMNS}
        FROM school_plans p
        WHERE {where_sql}
        ORDER BY p.province, p.budget_mad, p.threshold_min, p.objective
    """)
    rows = db.execute(query, params).fetchall()
    plans = [_plan_summary(r) for r in rows]
    return SchoolPlanListResponse(total_count=len(plans), plans=plans)


@router.get("/{plan_id}", response_model=SchoolPlanDetail)
def get_school_scenario(
    plan_id: str,
    db: Session = Depends(get_db),
    province: Optional[str] = Query(None, description="Optional province when looking up unprefixed base_plan_id"),
) -> SchoolPlanDetail:
    """Retrieve a primary-school scenario and its selected site coordinates."""
    has_base = table_has_column(db, "school_plans", "base_plan_id")
    where_sql, params = build_plan_lookup(plan_id, province, has_base_plan_id=has_base)
    base_col = "p.base_plan_id," if has_base else ""
    plan_query = text(f"""
        SELECT {base_col} {_PLAN_COLUMNS}
        FROM school_plans p
        WHERE {where_sql}
        LIMIT 1
    """)
    plan_row = db.execute(plan_query, params).fetchone()
    if not plan_row:
        raise HTTPException(status_code=404, detail=f"School scenario '{plan_id}' not found.")

    site_params: dict[str, str] = {"plan_id": str(plan_row.plan_id)}
    site_where = "s.plan_id = :plan_id"
    if getattr(plan_row, "province", None):
        site_where += " AND LOWER(s.province) = LOWER(:province)"
        site_params["province"] = str(plan_row.province)
    sites_query = text(f"""
        SELECT
            s.plan_id,
            s.site_id,
            s.commune_code,
            s.commune_name_fr,
            s.school_suitability,
            s.dist_nearest_primary_school_km,
            s.cost_mad,
            s.constraint_status,
            s.in_protected_area_osm,
            s.in_forest_osm,
            s.flood_zone_100yr_jrc,
            s.flood_zone_500yr_jrc,
            s.dist_river_m,
            s.province,
            s.lon,
            s.lat,
            ST_AsGeoJSON(s.geometry) AS geom_json
        FROM school_sites s
        WHERE {site_where}
        ORDER BY s.site_id
    """)
    site_rows = db.execute(sites_query, site_params).fetchall()

    sites = []
    for s in site_rows:
        geom_data = json.loads(s.geom_json) if s.geom_json else {
            "type": "Point",
            "coordinates": [s.lon, s.lat],
        }
        sites.append(
            SchoolSiteFeature(
                id=s.site_id,
                geometry=GeometryPoint(**geom_data),
                properties=SchoolSiteProperties(
                    site_id=s.site_id,
                    plan_id=s.plan_id,
                    commune_code=s.commune_code,
                    commune_name_fr=s.commune_name_fr,
                    school_suitability=s.school_suitability,
                    dist_nearest_primary_school_km=s.dist_nearest_primary_school_km,
                    cost_mad=s.cost_mad,
                    constraint_status=getattr(s, "constraint_status", None),
                    in_protected_area_osm=getattr(s, "in_protected_area_osm", None),
                    in_forest_osm=getattr(s, "in_forest_osm", None),
                    flood_zone_100yr_jrc=getattr(s, "flood_zone_100yr_jrc", None),
                    flood_zone_500yr_jrc=getattr(s, "flood_zone_500yr_jrc", None),
                    dist_river_m=getattr(s, "dist_river_m", None),
                    province=s.province,
                ),
            )
        )

    summary = _plan_summary(plan_row)
    return SchoolPlanDetail(**summary.model_dump(), sites=sites)
