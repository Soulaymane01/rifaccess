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
