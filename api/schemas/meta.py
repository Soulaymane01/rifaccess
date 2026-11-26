"""Pydantic models for health check and methodology metadata."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """System and database health status."""
    status: str
    database: str
    postgis_version: Optional[str] = None
    tables: Dict[str, int] = Field(..., description="Row counts for key tables")
    version: str = "0.5.0"
    timestamp: str


class DataSource(BaseModel):
    """Cataloged external dataset entry."""
    key: str
    name: str
    tier: str
    license: str
    url: Optional[str] = None
    note: Optional[str] = None


class MethodologyResponse(BaseModel):
    """Methodology, parameters, and licensing attributions (O-08)."""
    project: Dict[str, Any]
    thresholds_min: Dict[str, int]
    seasons: Dict[str, float]
    isolation: Dict[str, Any]
    constraints: Dict[str, Any] = Field(
        default_factory=dict,
        description="Stage 05c R2 constraint policy (hard exclusions and warnings)",
    )
    licensing_attributions: Dict[str, str]
    data_sources: List[DataSource]
