"""Pydantic models for R2 investment scenarios and candidate sites."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

from api.schemas.douar import GeometryPoint


class R2SiteProperties(BaseModel):
    """Attributes of a chosen candidate facility site in a scenario."""
    site_id: str
    plan_id: str
    commune_code: Optional[str] = None
    commune_name_fr: Optional[str] = None
    suitability: Optional[float] = Field(None, description="M2 presence prior score")
    cost_mad: float = Field(..., description="Estimated capital construction cost in MAD")
    constraint_status: Optional[str] = None
    in_protected_area_osm: Optional[int] = None
    in_forest_osm: Optional[int] = None
    flood_zone_100yr_jrc: Optional[int] = None
    flood_zone_500yr_jrc: Optional[int] = None
    dist_river_m: Optional[float] = None
    province: Optional[str] = None


class R2SiteFeature(BaseModel):
    """GeoJSON Feature for a candidate site."""
    type: str = "Feature"
    id: str
    geometry: GeometryPoint
    properties: R2SiteProperties


class R2PlanSummary(BaseModel):
    """Overview metrics for an R2 investment scenario."""
    plan_id: str
    base_plan_id: Optional[str] = None
    objective: str = Field(..., description="'efficient' | 'balanced' | 'equity_first'")
    demand_confidence: Optional[str] = Field(
        None, description="Demand universe used for primary siting: 'all' or 'high'"
    )
    equity_group: Optional[str] = Field(
        None, description="Equity group definition, e.g. 'vulnerability_intersection_eari'"
    )
    display_name: Optional[str] = None
    budget_mad: float
    threshold_min: int
    sites_selected: int
    cost_used_mad: float
    coverage_before_pct: float
    coverage_after_pct: float
    coverage_gain_pp: float
    people_reached: float
    cost_per_person_mad: Optional[float] = None
    uncovered_pop_before: Optional[int] = None
    uncovered_pop_after: Optional[int] = None
    most_vulnerable_before_pct: Optional[float] = None
    most_vulnerable_after_pct: Optional[float] = None
    most_vulnerable_newly_covered: Optional[int] = None
    mean_time_before_min: Optional[float] = None
    mean_time_after_min: Optional[float] = None
    selected_site_ids: Optional[str] = None
    selected_communes: Optional[str] = None
    status: str
    province: Optional[str] = None


class R2PlanDetail(R2PlanSummary):
    """Scenario detail with selected facility sites GeoJSON."""
    sites: List[R2SiteFeature] = []


class R2PlanListResponse(BaseModel):
    """List of precomputed scenarios."""
    total_count: int
    plans: List[R2PlanSummary]


class SolveRequest(BaseModel):
    """Parameters for on-demand facility placement optimization (R2 MCLP)."""
    budget_mad: float = Field(8_000_000, gt=0, description="Total capital budget in MAD")
    threshold_min: int = Field(60, ge=15, le=240, description="Target winter health travel-time threshold (min)")
    objective: Literal["efficient", "balanced", "equity_first"] = Field(
        "balanced", description="Optimization objective: efficient | balanced | equity_first"
    )
    cost_per_site_mad: Optional[float] = Field(
        None, gt=0, description="Capital cost per health centre (defaults to config/parameters.yml)"
    )
    max_per_commune: int = Field(1, ge=1, le=5, description="Maximum new facilities per commune (D-018)")
    high_confidence_only: bool = Field(
        False, description="D-015: restrict demand optimization to high-confidence douars"
    )
    time_limit_s: float = Field(15.0, ge=1.0, le=60.0, description="Solver time limit in seconds")
    province: str = Field(
        "Chefchaouen",
        description="Target TTH province name or slug (e.g. 'Chefchaouen', 'Al Hoceima')",
    )
