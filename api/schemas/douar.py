"""Pydantic models for Douar features and GeoJSON collections."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class GeometryPoint(BaseModel):
    """GeoJSON Point geometry."""
    type: str = "Point"
    coordinates: List[float] = Field(..., description="[longitude, latitude]")


class DouarR1Metrics(BaseModel):
    """M1 Access Model & R1 Diagnostic metrics."""
    y_true_winter_health_min: Optional[float] = Field(
        None, description="Ground truth GIS winter travel time to health centre (min)"
    )
    m1_pred_cv: Optional[float] = Field(
        None, description="M1 cross-validated point prediction (min)"
    )
    m1_q10_cv: Optional[float] = Field(
        None, description="M1 10th percentile lower bound (80% interval)"
    )
    m1_q90_cv: Optional[float] = Field(
        None, description="M1 90th percentile upper bound (80% interval)"
    )
    m1_residual: Optional[float] = Field(
        None, description="Prediction residual: y_true - m1_pred"
    )
    m1_interval_width: Optional[float] = Field(
        None, description="Calibrated uncertainty interval width: q90 - q10"
    )
    prediction_source: Optional[str] = Field(
        None,
        description=(
            "Source of the access value: 'stage05_gis' (Stage 05 GIS access), "
            "'regional_m1_surrogate' (M1 surrogate only), or 'm1_cv'."
        ),
    )


class DouarProperties(BaseModel):
    """Douar attributes and diagnostic flags."""
    douar_code: str = Field(..., description="13-digit zero-padded national douar code")
    douar_ar: Optional[str] = None
    commune_code: str = Field(..., description="7-digit commune code (prefixed with 1)")
    commune_fr: Optional[str] = None
    commune_ar: Optional[str] = None
    province_fr: Optional[str] = None
    fraction_ar: Optional[str] = None
    population: Optional[float] = Field(None, description="HCP RGPH 2024 population")
    households: Optional[float] = Field(None, description="HCP RGPH 2024 households")
    dist_paved_road_km: Optional[float] = Field(None, description="Distance to paved road (km)")
    dist_health_centre_km: Optional[float] = Field(None, description="Euclidean distance to health centre (km)")
    confidence: str = Field(
        ..., description="Geolocation confidence tier: 'high' | 'medium' | 'unlocated'"
    )
    confidence_score: Optional[float] = Field(
        None, description="Numerical confidence score between 0.00 and 1.00"
    )
    geolocation_method: Optional[str] = None
    matched_osm_id: Optional[str] = None
    matched_osm_name: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    vulnerability_pct: Optional[float] = Field(None, description="HCP vulnerability percentile")
    share_under_15: Optional[float] = Field(None, description="Share of population under 15 (%)")
    share_60_plus: Optional[float] = Field(None, description="Share of population aged 60+ (%)")
    primary_age_population: Optional[float] = Field(
        None, description="HCP 7–12 population allocated to the douar (primary-school cohort)"
    )
    primary_age_share: Optional[float] = Field(
        None, description="Primary-school-age population / total population"
    )
    primary_enrollment_pct: Optional[float] = Field(
        None, description="Commune 6–11 enrollment rate, 2023/2024 (%)"
    )
    time_health_winter_min: Optional[float] = Field(None, description="Winter travel time to health centre (min)")
    time_health_summer_min: Optional[float] = Field(None, description="Summer travel time to health centre (min)")
    time_primary_school_winter_min: Optional[float] = None
    time_college_winter_min: Optional[float] = None
    time_hospital_winter_min: Optional[float] = None
    time_road_winter_min: Optional[float] = None
    isolation_score_winter: Optional[float] = Field(None, description="R1 composite isolation score")
    isolated_flag_winter: Optional[int] = Field(None, description="1 if beyond 60-min threshold in winter")
    rai_classic: Optional[int] = None
    rai_time_winter: Optional[int] = None
    reasons_winter: Optional[str] = Field(None, description="Diagnostic reasons for isolation")
    isolation_rank: Optional[int] = None
    regional_isolation_rank: Optional[int] = None
    eari: Optional[float] = Field(None, description="Effective Access & Resilience Index (0–100)")
    eari_rank: Optional[int] = Field(None, description="Province EARI rank, 1 = most isolated")
    regional_eari_rank: Optional[int] = Field(None, description="TTH-wide EARI rank, 1 = most isolated")
    eari_top20: Optional[int] = Field(None, description="1 if in the EARI top 20%")
    equity_intersection: Optional[int] = Field(
        None, description="1 if high vulnerability AND high EARI (R2 equity group)"
    )
    service_bundle: Optional[int] = Field(None, description="Essential services within thresholds (0–5)")
    access_deficit: Optional[float] = None
    seasonal_penalty: Optional[float] = None
    capacity_gap: Optional[float] = None
    abi_total: Optional[float] = Field(None, description="Access Burden, person-hours/year")
    abi_per_capita: Optional[float] = None
    school_eari: Optional[float] = Field(None, description="School EARI (0–100)")
    school_eari_rank: Optional[int] = None
    school_eari_top20: Optional[int] = None
    school_equity_intersection: Optional[int] = Field(
        None, description="1 if high primary-age need AND high school EARI"
    )
    school_access_deficit: Optional[float] = None
    school_seasonal_penalty: Optional[float] = None
    nearest_primary_school_id: Optional[str] = None
    nearest_primary_school_name: Optional[str] = None
    r1: Optional[DouarR1Metrics] = None


class DouarFeature(BaseModel):
    """Standard GeoJSON Feature for a single douar."""
    type: str = "Feature"
    id: str
    geometry: Optional[GeometryPoint] = Field(
        None, description="Null for douars whose coordinates are not known"
    )
    properties: DouarProperties


class DouarFeatureCollection(BaseModel):
    """Standard GeoJSON FeatureCollection for douars."""
    type: str = "FeatureCollection"
    total_count: int
    features: List[DouarFeature]
