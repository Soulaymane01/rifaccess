"""Router for health and education facility inventory."""

from __future__ import annotations

import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import canonical_province_or_raw, get_db
from api.schemas.douar import GeometryPoint
from api.schemas.facility import (
    FacilityFeature,
    FacilityFeatureCollection,
    FacilityProperties,
)

router = APIRouter(prefix="/facilities", tags=["Facilities"])


@router.get("", response_model=FacilityFeatureCollection)
def list_facilities(
    type: Optional[str] = Query(
        None,
        description="Controlled vocab: 'health_centre', 'hospital', 'primary_school', 'college'",
    ),
    province: Optional[str] = Query(None, description="Filter by province (e.g. 'Chefchaouen')"),
    commune_code: Optional[str] = Query(None, description="Filter by commune code"),
    limit: int = Query(500, ge=1, le=2000, description="Page size limit"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
) -> FacilityFeatureCollection:
    """List facilities in the fused TTH inventory with capacity weights and geometries."""
    where_clauses = ["1=1"]
    params: dict = {"limit": limit, "offset": offset}

    if type:
        where_clauses.append("LOWER(f.type) = LOWER(:type)")
        params["type"] = type
    if province:
        where_clauses.append("LOWER(f.province) = LOWER(:province)")
        params["province"] = canonical_province_or_raw(province)
    if commune_code:
        where_clauses.append("f.commune_code = :commune_code")
        params["commune_code"] = commune_code

    where_sql = " AND ".join(where_clauses)

    count_query = text(f"""
        SELECT COUNT(*)
        FROM facilities_tth f
        WHERE {where_sql}
    """)
    total_count = db.execute(count_query, params).scalar() or 0

    query = text(f"""
        SELECT 
            f.facility_id,
            f.name,
            f.type,
            f.supply,
            f.commune_code,
            f.province,
            f.source,
            f.confidence,
            ST_AsGeoJSON(f.geometry) AS geom_json
        FROM facilities_tth f
        WHERE {where_sql}
        ORDER BY f.facility_id
        LIMIT :limit OFFSET :offset
    """)

    rows = db.execute(query, params).fetchall()

    features = []
    for r in rows:
        geom_data = json.loads(r.geom_json) if r.geom_json else None
        props = FacilityProperties(
            facility_id=r.facility_id,
            name=r.name,
            type=r.type,
            supply=r.supply,
            commune_code=r.commune_code,
            province=r.province,
            source=r.source,
            confidence=r.confidence,
        )
        features.append(
            FacilityFeature(
                id=r.facility_id,
                geometry=GeometryPoint(**geom_data) if geom_data else None,
                properties=props,
            )
        )

    return FacilityFeatureCollection(
        total_count=total_count,
        features=features,
    )


@router.get("/{facility_id}", response_model=FacilityFeature)
def get_facility(
    facility_id: str,
    db: Session = Depends(get_db),
) -> FacilityFeature:
    """Retrieve details and location for a specific facility."""
    query = text("""
        SELECT 
            f.facility_id,
            f.name,
            f.type,
            f.supply,
            f.commune_code,
            f.province,
            f.source,
            f.confidence,
            ST_AsGeoJSON(f.geometry) AS geom_json
        FROM facilities_tth f
        WHERE f.facility_id = :fid
        LIMIT 1
    """)

    row = db.execute(query, {"fid": facility_id.strip()}).fetchone()
    if not row:
        raise HTTPException(
            status_code=404,
            detail=f"Facility '{facility_id}' not found.",
        )

    geom_data = json.loads(row.geom_json) if row.geom_json else None
    props = FacilityProperties(
        facility_id=row.facility_id,
        name=row.name,
        type=row.type,
        supply=row.supply,
        commune_code=row.commune_code,
        province=row.province,
        source=row.source,
        confidence=row.confidence,
    )

    return FacilityFeature(
        id=row.facility_id,
        geometry=GeometryPoint(**geom_data) if geom_data else None,
        properties=props,
    )
