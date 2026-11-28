"""Pydantic models for Facility features and GeoJSON collections."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from api.schemas.douar import GeometryPoint


class FacilityProperties(BaseModel):
    """Facility attributes and capacity weight."""
    facility_id: str = Field(..., description="Unique facility identifier")
    name: Optional[str] = None
    type: str = Field(
        ...,
        description="Controlled vocabulary: 'health_centre' | 'hospital' | 'primary_school' | 'college'",
    )
    supply: Optional[float] = Field(
        None, description="Normalized capacity/supply weight (0.2, 0.5, 1.0)"
    )
    commune_code: Optional[str] = None
    province: Optional[str] = None
    source: Optional[str] = None
    confidence: Optional[float] = None


class FacilityFeature(BaseModel):
    """Standard GeoJSON Feature for a facility."""
    type: str = "Feature"
    id: str
    geometry: Optional[GeometryPoint] = Field(
        None, description="Null for facilities whose coordinates are not known"
    )
    properties: FacilityProperties


class FacilityFeatureCollection(BaseModel):
    """Standard GeoJSON FeatureCollection for facilities."""
    type: str = "FeatureCollection"
    total_count: int
    features: List[FacilityFeature]
