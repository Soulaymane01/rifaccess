"""Pydantic models for Commune features and GeoJSON collections."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CommuneProperties(BaseModel):
    """Commune administrative and demographic indicators."""
    commune_code: str = Field(..., description="Unique commune code")
    commune_name_fr: Optional[str] = None
    commune_name_ar: Optional[str] = None
    province: Optional[str] = None
    population_2024: Optional[int] = None
    rural_population_2024: Optional[int] = None
    commune_type: Optional[str] = Field(None, description="'urban' | 'rural'")
    osm_id: Optional[str] = None
    match_score: Optional[float] = None
    douars_count: Optional[int] = Field(0, description="Total number of geolocated douars in commune")
    pct_covered_60_winter: Optional[float] = Field(None, description="Share of population within 60 min health access in winter")
    pct_covered_60_summer: Optional[float] = None
    population_beyond_60_winter: Optional[int] = Field(None, description="Total population beyond 60 min health access in winter")
    mean_time_health_winter_min: Optional[float] = None
    mean_vulnerability_pct: Optional[float] = None
    mean_isolation_score_winter: Optional[float] = None
    mean_eari: Optional[float] = Field(None, description="Population-weighted health EARI")
    equity_intersection_douars: Optional[int] = Field(
        None, description="Douars in the health equity group (vulnerability ∩ EARI)"
    )
    equity_intersection_population: Optional[int] = None
    primary_age_population: Optional[float] = Field(
        None, description="HCP 7–12 population in the commune"
    )
    mean_primary_enrollment_pct: Optional[float] = Field(
        None, description="Population-weighted 6–11 enrollment rate (%)"
    )
    mean_school_eari: Optional[float] = Field(None, description="Population-weighted school EARI")
    school_equity_intersection_douars: Optional[int] = Field(
        None, description="Douars in the school equity group (primary-age need ∩ school EARI)"
    )
    school_equity_intersection_population: Optional[int] = None
    school_equity_intersection_children: Optional[float] = None
    r1_priority_rank: Optional[int] = Field(None, description="1 = highest priority commune within province under R1 diagnosis")
    regional_priority_rank: Optional[int] = Field(None, description="1 = highest priority commune across TTH under R1 diagnosis")


class CommuneFeature(BaseModel):
    """Standard GeoJSON Feature for a commune with boundary geometry."""
    type: str = "Feature"
    id: str
    geometry: Optional[Dict[str, Any]] = None
    properties: CommuneProperties


class CommuneFeatureCollection(BaseModel):
    """Standard GeoJSON FeatureCollection for communes."""
    type: str = "FeatureCollection"
    total_count: int
    features: List[CommuneFeature]
