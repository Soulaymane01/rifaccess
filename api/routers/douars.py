"""Router for douar features, attributes, and R1 diagnostic metrics."""

from __future__ import annotations

import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import get_db
from api.schemas.douar import (
    DouarFeature,
    DouarFeatureCollection,
    DouarProperties,
    DouarR1Metrics,
    GeometryPoint,
)

router = APIRouter(tags=["Douars & Villages"])


def _parse_point_geometry(
    geom_json: Optional[str],
    lon: Optional[float] = None,
    lat: Optional[float] = None,
) -> Optional[GeometryPoint]:
    """Build a GeoJSON Point geometry, or return None for unlocated douars."""
    if geom_json:
        parsed = json.loads(geom_json)
        if parsed and parsed.get("coordinates"):
            return GeometryPoint(**parsed)
    if lon is not None and lat is not None:
        return GeometryPoint(type="Point", coordinates=[lon, lat])
    return None


@router.get("/douars", response_model=DouarFeatureCollection)
@router.get("/villages", response_model=DouarFeatureCollection)
def list_douars(
    province: Optional[str] = Query(None, description="Filter by province (e.g. 'Chefchaouen')"),
    commune_code: Optional[str] = Query(None, description="Filter by commune code (e.g. '11510303')"),
    confidence: Optional[str] = Query(None, description="Filter by confidence tier: 'high', 'medium', 'unlocated'"),
    has_r1: Optional[bool] = Query(None, description="Filter douars with R1/M1 prediction values"),
    limit: int = Query(100, ge=1, le=3500, description="Page size limit"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
) -> DouarFeatureCollection:
    """List and filter geolocated douars/villages with diagnostic metrics and GeoJSON geometries."""
    # Build query filters
    where_clauses = ["1=1"]
    params: dict = {"limit": limit, "offset": offset}

    if province:
        where_clauses.append("LOWER(d.province_fr) = LOWER(:province)")
        params["province"] = province
    if commune_code:
        where_clauses.append("d.commune_code = :commune_code")
        params["commune_code"] = commune_code
    if confidence:
        where_clauses.append("LOWER(d.confidence) = LOWER(:confidence)")
        params["confidence"] = confidence
    if has_r1 is True:
        where_clauses.append("(m.m1_pred_cv IS NOT NULL OR v.m1_pred_winter_min IS NOT NULL OR t.m1_pred_cv IS NOT NULL)")
    elif has_r1 is False:
        where_clauses.append("(m.m1_pred_cv IS NULL AND v.m1_pred_winter_min IS NULL AND t.m1_pred_cv IS NULL)")

    where_sql = " AND ".join(where_clauses)

    count_query = text(f"""
        SELECT COUNT(*)
        FROM douars_geolocated d
        LEFT JOIN r1_m1 m ON d.douar_code = m.douar_code
        LEFT JOIN r1_villages v ON d.douar_code = v.douar_code
        LEFT JOIN r1_m1_tth t ON d.douar_code = t.douar_code
        WHERE {where_sql}
    """)
    total_count = db.execute(count_query, params).scalar() or 0

    query = text(f"""
        SELECT 
            d.douar_code,
            d.douar_ar,
            d.commune_code,
            d.commune_fr,
            d.commune_ar,
            d.province_fr,
            d.fraction_ar,
            d.population,
            d.households,
            d.dist_paved_road_km,
            d.dist_health_centre_km,
            d.confidence,
            d.confidence_score,
            d.geolocation_method,
            d.matched_osm_id,
            d.matched_osm_name,
            d.lat,
            d.lon,
            ST_AsGeoJSON(d.geometry) AS geom_json,
            COALESCE(v.m1_pred_winter_min, t.m1_pred_cv, m.m1_pred_cv) AS m1_pred_cv,
            COALESCE(v.m1_p10_winter_min, t.m1_q10_cv, m.m1_q10_cv) AS m1_q10_cv,
            COALESCE(v.m1_q90_winter_min, t.m1_q90_cv, m.m1_q90_cv) AS m1_q90_cv,
            COALESCE(v.m1_residual_min, t.m1_residual, m.m1_residual) AS m1_residual,
            COALESCE(v.m1_interval_width_min, t.m1_interval_width, m.m1_interval_width) AS m1_interval_width,
            COALESCE(v.time_health_winter_min, t.y_true_winter_health_min, m.y_true_winter_health_min) AS y_true_winter_health_min,
            v.vulnerability_pct,
            v.share_under_15,
            v.share_60_plus,
            v.primary_age_population,
            v.primary_age_share,
            v.primary_enrollment_pct,
            v.time_health_winter_min,
            v.time_health_summer_min,
            v.time_primary_school_winter_min,
            v.time_college_winter_min,
            v.time_hospital_winter_min,
            v.time_road_winter_min,
            v.isolation_score_winter,
            v.isolated_flag_winter,
            v.rai_classic,
            v.rai_time_winter,
            v.reasons_winter,
            v.isolation_rank,
            v.eari,
            v.eari_rank,
            v.eari_top20,
            v.equity_intersection,
            v.service_bundle,
            v.access_deficit,
            v.seasonal_penalty,
            v.capacity_gap,
            v.abi_total,
            v.abi_per_capita,
            v.school_eari,
            v.school_eari_rank,
            v.school_eari_top20,
            v.school_equity_intersection,
            v.school_access_deficit,
            v.school_seasonal_penalty,
            v.nearest_primary_school_id,
            v.nearest_primary_school_name,
            CASE
                WHEN v.douar_code IS NOT NULL THEN 'stage05_gis'
                WHEN t.douar_code IS NOT NULL THEN 'regional_m1_surrogate'
                WHEN m.douar_code IS NOT NULL THEN 'm1_cv'
                ELSE NULL
            END AS prediction_source
        FROM douars_geolocated d
        LEFT JOIN r1_m1 m ON d.douar_code = m.douar_code
        LEFT JOIN r1_villages v ON d.douar_code = v.douar_code
        LEFT JOIN r1_m1_tth t ON d.douar_code = t.douar_code
        WHERE {where_sql}
        ORDER BY d.douar_code
        LIMIT :limit OFFSET :offset
    """)

    rows = db.execute(query, params).fetchall()

    features = []
    for r in rows:
        geom_point = _parse_point_geometry(r.geom_json, r.lon, r.lat)
        
        r1_metrics = None
        if r.m1_pred_cv is not None or r.y_true_winter_health_min is not None:
            r1_metrics = DouarR1Metrics(
                y_true_winter_health_min=r.y_true_winter_health_min,
                m1_pred_cv=r.m1_pred_cv,
                m1_q10_cv=r.m1_q10_cv,
                m1_q90_cv=r.m1_q90_cv,
                m1_residual=r.m1_residual,
                m1_interval_width=r.m1_interval_width,
                prediction_source=r.prediction_source,
            )

        props = DouarProperties(
            douar_code=r.douar_code,
            douar_ar=r.douar_ar,
            commune_code=r.commune_code,
            commune_fr=r.commune_fr,
            commune_ar=r.commune_ar,
            province_fr=r.province_fr,
            fraction_ar=r.fraction_ar,
            population=r.population,
            households=r.households,
            dist_paved_road_km=r.dist_paved_road_km,
            dist_health_centre_km=r.dist_health_centre_km,
            confidence=r.confidence,
            confidence_score=r.confidence_score,
            geolocation_method=r.geolocation_method,
            matched_osm_id=r.matched_osm_id,
            matched_osm_name=r.matched_osm_name,
            lat=r.lat,
            lon=r.lon,
            vulnerability_pct=r.vulnerability_pct,
            share_under_15=r.share_under_15,
            share_60_plus=r.share_60_plus,
            primary_age_population=r.primary_age_population,
            primary_age_share=r.primary_age_share,
            primary_enrollment_pct=r.primary_enrollment_pct,
            time_health_winter_min=r.time_health_winter_min,
            time_health_summer_min=r.time_health_summer_min,
            time_primary_school_winter_min=r.time_primary_school_winter_min,
            time_college_winter_min=r.time_college_winter_min,
            time_hospital_winter_min=r.time_hospital_winter_min,
            time_road_winter_min=r.time_road_winter_min,
            isolation_score_winter=r.isolation_score_winter,
            isolated_flag_winter=r.isolated_flag_winter,
            rai_classic=r.rai_classic,
            rai_time_winter=r.rai_time_winter,
            reasons_winter=r.reasons_winter,
            isolation_rank=r.isolation_rank,
            eari=r.eari,
            eari_rank=r.eari_rank,
            eari_top20=r.eari_top20,
            equity_intersection=r.equity_intersection,
            service_bundle=r.service_bundle,
            access_deficit=r.access_deficit,
            seasonal_penalty=r.seasonal_penalty,
            capacity_gap=r.capacity_gap,
            abi_total=r.abi_total,
            abi_per_capita=r.abi_per_capita,
            school_eari=r.school_eari,
            school_eari_rank=r.school_eari_rank,
            school_eari_top20=r.school_eari_top20,
            school_equity_intersection=r.school_equity_intersection,
            school_access_deficit=r.school_access_deficit,
            school_seasonal_penalty=r.school_seasonal_penalty,
            nearest_primary_school_id=r.nearest_primary_school_id,
            nearest_primary_school_name=r.nearest_primary_school_name,
            r1=r1_metrics,
        )

        features.append(
            DouarFeature(
                id=r.douar_code,
                geometry=geom_point,
                properties=props,
            )
        )

    return DouarFeatureCollection(
        total_count=total_count,
        features=features,
    )


@router.get("/douars/{douar_code}", response_model=DouarFeature)
@router.get("/villages/{douar_code}", response_model=DouarFeature)
def get_douar(
    douar_code: str,
    db: Session = Depends(get_db),
) -> DouarFeature:
    """Retrieve diagnostic details, geometry, and R1 metrics for a single douar/village."""
    raw_code = douar_code.strip()
    padded_code = raw_code.zfill(13) if raw_code.isdigit() else raw_code

    query = text("""
        SELECT 
            d.douar_code,
            d.douar_ar,
            d.commune_code,
            d.commune_fr,
            d.commune_ar,
            d.province_fr,
            d.fraction_ar,
            d.population,
            d.households,
            d.dist_paved_road_km,
            d.dist_health_centre_km,
            d.confidence,
            d.confidence_score,
            d.geolocation_method,
            d.matched_osm_id,
            d.matched_osm_name,
            d.lat,
            d.lon,
            ST_AsGeoJSON(d.geometry) AS geom_json,
            COALESCE(v.m1_pred_winter_min, t.m1_pred_cv, m.m1_pred_cv) AS m1_pred_cv,
            COALESCE(v.m1_p10_winter_min, t.m1_q10_cv, m.m1_q10_cv) AS m1_q10_cv,
            COALESCE(v.m1_q90_winter_min, t.m1_q90_cv, m.m1_q90_cv) AS m1_q90_cv,
            COALESCE(v.m1_residual_min, t.m1_residual, m.m1_residual) AS m1_residual,
            COALESCE(v.m1_interval_width_min, t.m1_interval_width, m.m1_interval_width) AS m1_interval_width,
            COALESCE(v.time_health_winter_min, t.y_true_winter_health_min, m.y_true_winter_health_min) AS y_true_winter_health_min,
            v.vulnerability_pct,
            v.share_under_15,
            v.share_60_plus,
            v.primary_age_population,
            v.primary_age_share,
            v.primary_enrollment_pct,
            v.time_health_winter_min,
            v.time_health_summer_min,
            v.time_primary_school_winter_min,
            v.time_college_winter_min,
            v.time_hospital_winter_min,
            v.time_road_winter_min,
            v.isolation_score_winter,
            v.isolated_flag_winter,
            v.rai_classic,
            v.rai_time_winter,
            v.reasons_winter,
            v.isolation_rank,
            v.eari,
            v.eari_rank,
            v.eari_top20,
            v.equity_intersection,
            v.service_bundle,
            v.access_deficit,
            v.seasonal_penalty,
            v.capacity_gap,
            v.abi_total,
            v.abi_per_capita,
            v.school_eari,
            v.school_eari_rank,
            v.school_eari_top20,
            v.school_equity_intersection,
            v.school_access_deficit,
            v.school_seasonal_penalty,
            v.nearest_primary_school_id,
            v.nearest_primary_school_name,
            CASE
                WHEN v.douar_code IS NOT NULL THEN 'stage05_gis'
                WHEN t.douar_code IS NOT NULL THEN 'regional_m1_surrogate'
                WHEN m.douar_code IS NOT NULL THEN 'm1_cv'
                ELSE NULL
            END AS prediction_source
        FROM douars_geolocated d
        LEFT JOIN r1_m1 m ON d.douar_code = m.douar_code
        LEFT JOIN r1_villages v ON d.douar_code = v.douar_code
        LEFT JOIN r1_m1_tth t ON d.douar_code = t.douar_code
        WHERE d.douar_code = :code OR d.douar_code = :padded_code
        LIMIT 1
    """)

    row = db.execute(query, {"code": raw_code, "padded_code": padded_code}).fetchone()
    if not row:
        raise HTTPException(
            status_code=404,
            detail=f"Douar '{douar_code}' not found.",
        )

    geom_point = _parse_point_geometry(row.geom_json, row.lon, row.lat)
    
    r1_metrics = None
    if row.m1_pred_cv is not None or row.y_true_winter_health_min is not None:
        r1_metrics = DouarR1Metrics(
            y_true_winter_health_min=row.y_true_winter_health_min,
            m1_pred_cv=row.m1_pred_cv,
            m1_q10_cv=row.m1_q10_cv,
            m1_q90_cv=row.m1_q90_cv,
            m1_residual=row.m1_residual,
            m1_interval_width=row.m1_interval_width,
            prediction_source=row.prediction_source,
        )

    props = DouarProperties(
        douar_code=row.douar_code,
        douar_ar=row.douar_ar,
        commune_code=row.commune_code,
        commune_fr=row.commune_fr,
        commune_ar=row.commune_ar,
        province_fr=row.province_fr,
        fraction_ar=row.fraction_ar,
        population=row.population,
        households=row.households,
        dist_paved_road_km=row.dist_paved_road_km,
        dist_health_centre_km=row.dist_health_centre_km,
        confidence=row.confidence,
        confidence_score=row.confidence_score,
        geolocation_method=row.geolocation_method,
        matched_osm_id=row.matched_osm_id,
        matched_osm_name=row.matched_osm_name,
        lat=row.lat,
        lon=row.lon,
        vulnerability_pct=row.vulnerability_pct,
        share_under_15=row.share_under_15,
        share_60_plus=row.share_60_plus,
        primary_age_population=row.primary_age_population,
        primary_age_share=row.primary_age_share,
        primary_enrollment_pct=row.primary_enrollment_pct,
        time_health_winter_min=row.time_health_winter_min,
        time_health_summer_min=row.time_health_summer_min,
        time_primary_school_winter_min=row.time_primary_school_winter_min,
        time_college_winter_min=row.time_college_winter_min,
        time_hospital_winter_min=row.time_hospital_winter_min,
        time_road_winter_min=row.time_road_winter_min,
        isolation_score_winter=row.isolation_score_winter,
        isolated_flag_winter=row.isolated_flag_winter,
        rai_classic=row.rai_classic,
        rai_time_winter=row.rai_time_winter,
        reasons_winter=row.reasons_winter,
        isolation_rank=row.isolation_rank,
        eari=row.eari,
        eari_rank=row.eari_rank,
        eari_top20=row.eari_top20,
        equity_intersection=row.equity_intersection,
        service_bundle=row.service_bundle,
        access_deficit=row.access_deficit,
        seasonal_penalty=row.seasonal_penalty,
        capacity_gap=row.capacity_gap,
        abi_total=row.abi_total,
        abi_per_capita=row.abi_per_capita,
        school_eari=row.school_eari,
        school_eari_rank=row.school_eari_rank,
        school_eari_top20=row.school_eari_top20,
        school_equity_intersection=row.school_equity_intersection,
        school_access_deficit=row.school_access_deficit,
        school_seasonal_penalty=row.school_seasonal_penalty,
        nearest_primary_school_id=row.nearest_primary_school_id,
        nearest_primary_school_name=row.nearest_primary_school_name,
        r1=r1_metrics,
    )

    return DouarFeature(
        id=row.douar_code,
        geometry=geom_point,
        properties=props,
    )
