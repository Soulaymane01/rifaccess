"""Router for commune boundaries, indicators, and aggregated statistics."""

from __future__ import annotations

import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import canonical_province_or_raw, get_db
from api.schemas.commune import (
    CommuneFeature,
    CommuneFeatureCollection,
    CommuneProperties,
)

router = APIRouter(prefix="/communes", tags=["Communes"])


_COMMUNE_SELECT_COLS = """
            c.commune_code,
            c.commune_name_fr,
            c.commune_name_ar,
            c.province,
            c.population_2024,
            c.rural_population_2024,
            c.commune_type,
            c.osm_id,
            c.match_score,
            COALESCE(cnt.cnt, 0) AS douars_count,
            rc.pct_covered_60_winter,
            rc.pct_covered_60_summer,
            rc.population_beyond_60_winter,
            rc.mean_time_health_winter_min,
            rc.mean_vulnerability_pct,
            rc.mean_isolation_score_winter,
            rc.mean_eari,
            rc.equity_intersection_douars,
            rc.equity_intersection_population,
            rc.primary_age_population,
            rc.mean_primary_enrollment_pct,
            rc.mean_school_eari,
            rc.school_equity_intersection_douars,
            rc.school_equity_intersection_population,
            rc.school_equity_intersection_children,
            rc.r1_priority_rank,
            rc.regional_priority_rank
"""


def _build_commune_feature(r) -> CommuneFeature:
    geom_data = json.loads(r.geom_json) if r.geom_json else None
    props = CommuneProperties(
        commune_code=r.commune_code,
        commune_name_fr=r.commune_name_fr,
        commune_name_ar=r.commune_name_ar,
        province=r.province,
        population_2024=r.population_2024,
        rural_population_2024=r.rural_population_2024,
        commune_type=r.commune_type,
        osm_id=r.osm_id,
        match_score=r.match_score,
        douars_count=r.douars_count,
        pct_covered_60_winter=r.pct_covered_60_winter,
        pct_covered_60_summer=r.pct_covered_60_summer,
        population_beyond_60_winter=r.population_beyond_60_winter,
        mean_time_health_winter_min=r.mean_time_health_winter_min,
        mean_vulnerability_pct=r.mean_vulnerability_pct,
        mean_isolation_score_winter=r.mean_isolation_score_winter,
        mean_eari=r.mean_eari,
        equity_intersection_douars=r.equity_intersection_douars,
        equity_intersection_population=r.equity_intersection_population,
        primary_age_population=r.primary_age_population,
        mean_primary_enrollment_pct=r.mean_primary_enrollment_pct,
        mean_school_eari=r.mean_school_eari,
        school_equity_intersection_douars=r.school_equity_intersection_douars,
        school_equity_intersection_population=r.school_equity_intersection_population,
        school_equity_intersection_children=r.school_equity_intersection_children,
        r1_priority_rank=r.r1_priority_rank,
        regional_priority_rank=getattr(r, "regional_priority_rank", None),
    )
    return CommuneFeature(
        id=r.commune_code,
        geometry=geom_data,
        properties=props,
    )


@router.get("", response_model=CommuneFeatureCollection)
def list_communes(
    province: Optional[str] = Query(None, description="Filter by province (e.g. 'Chefchaouen')"),
    commune_type: Optional[str] = Query(None, description="Filter by commune type ('rural' or 'urban')"),
    has_r1: Optional[bool] = Query(None, description="Filter communes with R1 rural indicators"),
    include_geometry: bool = Query(True, description="Whether to include polygon boundary geometry in GeoJSON"),
    limit: int = Query(150, ge=1, le=500, description="Page size limit"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
) -> CommuneFeatureCollection:
    """List communes in Tanger-Tétouan-Al Hoceima with demographics and douar counts."""
    where_clauses = ["1=1"]
    params: dict = {"limit": limit, "offset": offset, "include_geom": include_geometry}

    if province:
        where_clauses.append("LOWER(c.province) = LOWER(:province)")
        params["province"] = canonical_province_or_raw(province)
    if commune_type:
        where_clauses.append("LOWER(c.commune_type) = LOWER(:commune_type)")
        params["commune_type"] = commune_type
    if has_r1 is True:
        where_clauses.append("rc.commune_code IS NOT NULL")
    elif has_r1 is False:
        where_clauses.append("rc.commune_code IS NULL")

    where_sql = " AND ".join(where_clauses)

    count_query = text(f"""
        SELECT COUNT(*)
        FROM tth_communes c
        LEFT JOIN r1_communes rc ON c.commune_code = rc.commune_code
        WHERE {where_sql}
    """)
    total_count = db.execute(count_query, params).scalar() or 0

    query = text(f"""
        SELECT {_COMMUNE_SELECT_COLS},
               CASE WHEN :include_geom THEN ST_AsGeoJSON(c.geometry) ELSE NULL END AS geom_json
        FROM tth_communes c
        LEFT JOIN (
            SELECT commune_code, COUNT(*) AS cnt 
            FROM douars_geolocated 
            GROUP BY commune_code
        ) cnt ON c.commune_code = cnt.commune_code
        LEFT JOIN r1_communes rc ON c.commune_code = rc.commune_code
        WHERE {where_sql}
        ORDER BY c.commune_name_fr
        LIMIT :limit OFFSET :offset
    """)

    rows = db.execute(query, params).fetchall()
    features = [_build_commune_feature(r) for r in rows]

    return CommuneFeatureCollection(
        total_count=total_count,
        features=features,
    )


@router.get("/{commune_code}", response_model=CommuneFeature)
def get_commune(
    commune_code: str,
    db: Session = Depends(get_db),
) -> CommuneFeature:
    """Retrieve a single commune by code with boundary polygon and aggregated indicators."""
    query = text(f"""
        SELECT {_COMMUNE_SELECT_COLS},
               ST_AsGeoJSON(c.geometry) AS geom_json
        FROM tth_communes c
        LEFT JOIN (
            SELECT commune_code, COUNT(*) AS cnt 
            FROM douars_geolocated 
            GROUP BY commune_code
        ) cnt ON c.commune_code = cnt.commune_code
        LEFT JOIN r1_communes rc ON c.commune_code = rc.commune_code
        WHERE c.commune_code = :code
        LIMIT 1
    """)

    row = db.execute(query, {"code": commune_code.strip()}).fetchone()
    if not row:
        raise HTTPException(
            status_code=404,
            detail=f"Commune '{commune_code}' not found.",
        )

    return _build_commune_feature(row)
