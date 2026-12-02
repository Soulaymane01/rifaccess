"""Pydantic models for primary-school R2 scenarios and selected sites."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from api.schemas.douar import GeometryPoint


class SchoolSiteProperties(BaseModel):
    """Attributes of a selected primary-school site."""

    site_id: str
    plan_id: str
    commune_code: Optional[str] = None
    commune_name_fr: Optional[str] = None
    school_suitability: Optional[float] = Field(
        None, description="M2 school presence prior; descriptive, not a quality score"
    )
    dist_nearest_primary_school_km: Optional[float] = Field(
        None, description="Distance to the nearest existing primary school (km)"
    )
    cost_mad: float = Field(..., description="Estimated capital cost in MAD")
    constraint_status: Optional[str] = None
    in_protected_area_osm: Optional[int] = None
    in_forest_osm: Optional[int] = None
    flood_zone_100yr_jrc: Optional[int] = None
    flood_zone_500yr_jrc: Optional[int] = None
    dist_river_m: Optional[float] = None
    province: Optional[str] = None


class SchoolSiteFeature(BaseModel):
    """GeoJSON Feature for a selected primary-school site."""

    type: str = "Feature"
    id: str
    geometry: GeometryPoint
    properties: SchoolSiteProperties


class SchoolPlanSummary(BaseModel):
    """Overview metrics for a primary-school investment scenario."""

    plan_id: str
    base_plan_id: Optional[str] = None
    objective: str = Field(..., description="'efficient' | 'balanced' | 'equity_first'")
    demand_confidence: Optional[str] = Field(
        None, description="Demand universe used for primary siting: 'all' or 'high'"
    )
    equity_group: Optional[str] = Field(
        None, description="School equity group, e.g. 'primary_age_intersection_school_eari'"
    )
    display_name: Optional[str] = None
    budget_mad: float
    threshold_min: int
    sites_selected: int
    cost_used_mad: float
    coverage_before_pct: float
    coverage_after_pct: float
    coverage_gain_pp: float
    children_reached: float = Field(..., description="HCP 7–12 children newly within the threshold")
    people_reached: float = Field(..., description="Total people newly within the threshold")
    cost_per_child_mad: Optional[float] = None
    uncovered_children_before: Optional[int] = None
    uncovered_children_after: Optional[int] = None
    most_vulnerable_before_pct: Optional[float] = None
    most_vulnerable_after_pct: Optional[float] = None
    vulnerable_children_newly_covered: Optional[int] = None
    mean_time_before_min: Optional[float] = None
    mean_time_after_min: Optional[float] = None
    selected_site_ids: Optional[str] = None
    selected_communes: Optional[str] = None
    status: str
    province: Optional[str] = None


class SchoolPlanDetail(SchoolPlanSummary):
    """School scenario detail with selected site GeoJSON."""

    sites: List[SchoolSiteFeature] = []


class SchoolPlanListResponse(BaseModel):
    """List of precomputed primary-school scenarios."""

    total_count: int
    plans: List[SchoolPlanSummary]
