"""Router for health check and methodology / licensing metadata (O-08)."""

from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from api.deps import get_db
from api.schemas.meta import HealthResponse, MethodologyResponse
from rifaccess.config import load_parameters, load_sources

router = APIRouter(tags=["Metadata"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """System health check: verifies database connection, PostGIS extension, and table counts."""
    tables = {}
    postgis_version = None
    status = "ok"
    database_status = "connected"

    try:
        # Check PostGIS version
        postgis_version = db.execute(text("SELECT PostGIS_Version()")).scalar()

        # Query core tables row count
        for table in [
            "tth_communes", "facilities_tth", "douars_geolocated",
            "r1_m1", "r1_m1_tth", "r1_villages", "r1_communes",
            "r2_plans", "r2_sites", "school_plans", "school_sites",
        ]:
            try:
                cnt = db.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                tables[table] = cnt
            except Exception:
                tables[table] = -1

        # Flip status to degraded if any critical table is missing or empty
        CRITICAL_TABLES = {
            "tth_communes", "facilities_tth", "douars_geolocated",
            "r1_villages", "r2_plans",
        }
        degraded = [t for t in CRITICAL_TABLES if tables.get(t, -1) <= 0]
        if degraded:
            status = "degraded"
            database_status = f"critical tables missing or empty: {', '.join(sorted(degraded))}"

    except Exception as exc:
        status = "degraded"
        database_status = f"error: {str(exc)}"

    return HealthResponse(
        status=status,
        database=database_status,
        postgis_version=postgis_version,
        tables=tables,
        version="0.6.0",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )

@router.get("/methodology", response_model=MethodologyResponse)
def methodology() -> MethodologyResponse:
    """Return project configuration, service thresholds, and licensing attributions (O-08)."""
    params = load_parameters()
    sources = load_sources()

    licensing_attributions = {
        "OpenStreetMap": (
            "Data © OpenStreetMap contributors, licensed under the Open Data Commons "
            "Open Database License (ODbL) 1.0. Any derivative geodata must attribute OSM "
            "and remain open under ODbL terms."
        ),
        "HCP RGPH 2024": (
            "Haut-Commissariat au Plan du Royaume du Maroc (HCP). Recensement Général "
            "de la Population et de l'Habitat 2024. Open public statistical data."
        ),
        "Healthsites.io": (
            "Healthsites.io Open Health Facility Data, licensed under Open Database "
            "License (ODbL) / CC-BY-SA 3.0."
        ),
        "HDX COD-AB Morocco": (
            "UN OCHA Common Operational Datasets (COD-AB) for administrative boundaries, "
            "licensed under Creative Commons Attribution for Intergovernmental Organisations (CC-BY-IGO)."
        ),
        "Copernicus GLO-30": (
            "European Space Agency (ESA) Copernicus DEM GLO-30 30-metre digital elevation "
            "model, distributed under open and free access terms."
        ),
        "JRC CEMS-GLOFAS": (
            "Copernicus Emergency Management Service (CEMS) Global Flood Awareness "
            "System (GLOFAS) river flood hazard layers, 100-year and 500-year return "
            "periods, © European Union. Used as a screening constraint, not a "
            "property-level flood determination."
        ),
    }

    return MethodologyResponse(
        project=params.get("project", {}),
        thresholds_min=params.get("thresholds_min", {}),
        seasons=params.get("seasons", {}),
        isolation=params.get("isolation", {}),
        constraints=params.get("constraints", {}),
        licensing_attributions=licensing_attributions,
        data_sources=sources,
    )
