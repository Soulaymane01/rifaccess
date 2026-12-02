"""Integration and functional tests for RifAccess FastAPI backend."""

from __future__ import annotations

import pytest

# These are integration tests: keep the default local test run green when the
# API dependencies or PostGIS are not installed.
pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from api.main import app  # noqa: E402
from rifaccess.config import db_url  # noqa: E402


def _postgis_available() -> bool:
    try:
        engine = create_engine(db_url(), connect_args={"connect_timeout": 2})
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _postgis_available(),
    reason="PostGIS is not available; run `docker compose up -d` and `make db-load`.",
)

client = TestClient(app)


def test_root_redirect():
    """Root URL should redirect to /docs."""
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert "/docs" in response.headers["location"]


def test_health_endpoint():
    """Health check should return status 'ok' and postgis version."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["postgis_version"] is not None
    assert "3." in data["postgis_version"]
    assert data["tables"]["douars_geolocated"] > 0
    assert data["tables"]["tth_communes"] == 146
    assert data["tables"]["facilities_tth"] > 1000


def test_methodology_endpoint():
    """Methodology endpoint should return thresholds, seasons, and O-08 licensing."""
    response = client.get("/api/v1/methodology")
    assert response.status_code == 200
    data = response.json()

    # Thresholds check
    assert "thresholds_min" in data
    assert data["thresholds_min"]["health_centre"] == 60
    assert data["thresholds_min"]["hospital"] == 120

    # Seasons check
    assert data["seasons"]["summer"] == 1.0
    assert data["seasons"]["winter_moderate"] == 1.5
    assert data["constraints"]["exclude_protected_area"] is True
    assert data["constraints"]["exclude_flood_100yr"] is True

    # O-08 licensing attributions check
    licensing = data["licensing_attributions"]
    assert "OpenStreetMap" in licensing
    assert "ODbL" in licensing["OpenStreetMap"]
    assert "HCP RGPH 2024" in licensing


def test_douars_list():
    """Douars endpoint should return a GeoJSON FeatureCollection."""
    response = client.get("/api/v1/douars?limit=10")
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert data["total_count"] >= 3000
    assert len(data["features"]) == 10

    # Check feature structure and confidence tier preservation
    feat = data["features"][0]
    assert feat["type"] == "Feature"
    props = feat["properties"]
    assert "douar_code" in props
    assert "commune_code" in props
    assert props["confidence"] in ("high", "medium", "unlocated")
    if props["confidence"] == "unlocated":
        assert feat["geometry"] is None
        assert props["lat"] is None and props["lon"] is None
    else:
        assert feat["geometry"]["type"] == "Point"
        assert len(feat["geometry"]["coordinates"]) == 2
        assert 0.0 <= props["confidence_score"] <= 1.0


def test_unlocated_douars_have_null_geometry():
    """Unlocated douars must return geometry=None, not a [0, 0] fallback point."""
    resp = client.get("/api/v1/douars?confidence=unlocated&limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_count"] > 0
    for feat in data["features"]:
        assert feat["properties"]["confidence"] == "unlocated"
        assert feat["properties"]["confidence_score"] == 0.0
        assert feat["geometry"] is None
        assert feat["properties"]["lat"] is None
        assert feat["properties"]["lon"] is None

    code = data["features"][0]["properties"]["douar_code"]
    detail = client.get(f"/api/v1/douars/{code}")
    assert detail.status_code == 200
    assert detail.json()["geometry"] is None


def test_douars_filter_by_province_and_confidence():
    """Filter douars by province (including slug/accent variants) and confidence tier."""
    response = client.get("/api/v1/douars?province=Chefchaouen&confidence=high&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] > 0
    for feat in data["features"]:
        assert feat["properties"]["province_fr"].lower() == "chefchaouen"
        assert feat["properties"]["confidence"] == "high"

    for variant, expected in (
        ("al-hoceima", "Al Hoceima"),
        ("tetouan", "Tétouan"),
        ("mdiq fnideq", "M'diq-Fnideq"),
    ):
        vresp = client.get(f"/api/v1/douars?province={variant}&limit=1")
        assert vresp.status_code == 200
        vdata = vresp.json()
        assert vdata["total_count"] > 0
        assert vdata["features"][0]["properties"]["province_fr"] == expected


def test_douar_detail_and_r1_metrics():
    """Fetch a specific douar in Chefchaouen and verify R1 metrics."""
    # First get a Chefchaouen douar code that has R1 metrics
    list_resp = client.get("/api/v1/douars?province=Chefchaouen&has_r1=true&limit=1")
    assert list_resp.status_code == 200
    douar_code = list_resp.json()["features"][0]["properties"]["douar_code"]

    # Fetch detail
    response = client.get(f"/api/v1/douars/{douar_code}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == douar_code
    assert data["properties"]["r1"] is not None
    assert data["properties"]["r1"]["m1_pred_cv"] is not None
    assert data["properties"]["r1"]["m1_interval_width"] is not None
    assert data["properties"]["r1"]["prediction_source"] == "stage05_gis"
    assert data["properties"]["eari"] is not None
    assert data["properties"]["equity_intersection"] in (0, 1)
    assert data["properties"]["service_bundle"] is not None
    assert data["properties"]["school_eari"] is not None
    assert data["properties"]["school_equity_intersection"] in (0, 1)


def test_douar_detail_not_found():
    """Non-existent douar should return 404."""
    response = client.get("/api/v1/douars/9999999999999")
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_communes_list():
    """Communes endpoint should return GeoJSON polygon collection."""
    response = client.get("/api/v1/communes?limit=10")
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert data["total_count"] == 146
    assert len(data["features"]) == 10
    
    first = data["features"][0]
    assert first["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert "commune_code" in first["properties"]
    assert "douars_count" in first["properties"]


def test_communes_filter_province():
    """Filter communes by province Chefchaouen."""
    response = client.get("/api/v1/communes?province=Chefchaouen")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] == 28
    for feat in data["features"]:
        assert feat["properties"]["province"].lower() == "chefchaouen"


def test_commune_detail():
    """Fetch single commune details."""
    response = client.get("/api/v1/communes/11510303")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "11510303"
    assert data["properties"]["commune_name_fr"] == "Bab Berred"
    assert data["properties"]["douars_count"] > 0


def test_commune_not_found():
    """Non-existent commune returns 404."""
    response = client.get("/api/v1/communes/99999999")
    assert response.status_code == 404


def test_facilities_list_and_type_filter():
    """Facilities endpoint should return inventory with controlled vocab types."""
    response = client.get("/api/v1/facilities?type=health_centre&limit=20")
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert data["total_count"] > 0
    for feat in data["features"]:
        assert feat["properties"]["type"] == "health_centre"
        assert feat["geometry"] is None or feat["geometry"]["type"] == "Point"


def test_unlocated_facilities_have_null_geometry():
    """Unlocated facilities must return geometry=None, never a [0, 0] ocean point."""
    resp = client.get("/api/v1/facilities?limit=2000")
    assert resp.status_code == 200
    features = resp.json()["features"]
    for feat in features:
        if feat["geometry"] is not None:
            assert feat["geometry"]["coordinates"] != [0.0, 0.0]

    unlocated = [f for f in features if f["geometry"] is None]
    assert len(unlocated) > 0
    detail = client.get(f"/api/v1/facilities/{unlocated[0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["geometry"] is None


def test_facility_detail():
    """Fetch single facility."""
    list_resp = client.get("/api/v1/facilities?limit=1")
    assert list_resp.status_code == 200
    fid = list_resp.json()["features"][0]["properties"]["facility_id"]

    response = client.get(f"/api/v1/facilities/{fid}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == fid
    assert "supply" in data["properties"]


def test_facility_not_found():
    """Non-existent facility returns 404."""
    response = client.get("/api/v1/facilities/NON_EXISTENT_ID")
    assert response.status_code == 404


def test_villages_alias():
    """Verify /villages and /api/v1/villages alias return douars GeoJSON with handoff metrics."""
    resp1 = client.get("/api/v1/villages?limit=5")
    assert resp1.status_code == 200
    assert resp1.json()["type"] == "FeatureCollection"
    
    resp2 = client.get("/villages?limit=5")
    assert resp2.status_code == 200
    assert resp2.json()["type"] == "FeatureCollection"

    # Verify handoff diagnostic fields for Chefchaouen douar
    chef_resp = client.get("/api/v1/villages?province=Chefchaouen&limit=1")
    assert chef_resp.status_code == 200
    props = chef_resp.json()["features"][0]["properties"]
    assert props["time_health_winter_min"] is not None
    assert props["isolation_score_winter"] is not None
    assert props["r1"]["prediction_source"] == "stage05_gis"
    assert props["eari"] is not None
    assert props["equity_intersection"] in (0, 1)
    assert props["school_eari"] is not None


def test_scenarios_list():
    """Verify /api/v1/scenarios returns TTH precomputed investment plans across 8 provinces."""
    response = client.get("/api/v1/scenarios")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] == 216
    assert len(data["plans"]) == 216

    # Filter by province, budget, and threshold
    filtered = client.get(
        "/api/v1/scenarios?province=Chefchaouen&budget_mad=8000000&threshold_min=60"
    )
    assert filtered.status_code == 200
    fdata = filtered.json()
    assert fdata["total_count"] == 3  # efficient, balanced, equity_first
    objectives = {p["objective"] for p in fdata["plans"]}
    assert objectives == {"efficient", "balanced", "equity_first"}

    # All-TTH filter returns 8 provinces * 3 objectives = 24 plans
    tth_filtered = client.get("/api/v1/scenarios?budget_mad=8000000&threshold_min=60")
    assert tth_filtered.status_code == 200
    assert tth_filtered.json()["total_count"] == 24


def test_scenario_detail_and_selected_sites():
    """Verify /api/v1/scenarios/{plan_id} returns plan metrics and GeoJSON selected sites."""
    response = client.get("/api/v1/scenarios/balanced_8M_60min")
    assert response.status_code == 200
    data = response.json()
    assert data["plan_id"] == "balanced_8M_60min"
    assert data["province"] == "Chefchaouen"
    assert data["budget_mad"] == 8_000_000
    assert data["threshold_min"] == 60
    assert data["coverage_gain_pp"] > 0
    assert data["equity_group"] == "vulnerability_intersection_eari"
    assert len(data["sites"]) == 2

    # Check site GeoJSON point feature
    site = data["sites"][0]
    assert site["type"] == "Feature"
    assert site["geometry"]["type"] == "Point"
    assert len(site["geometry"]["coordinates"]) == 2
    assert site["properties"]["cost_mad"] == 4_000_000
    assert site["properties"]["commune_name_fr"] is not None
    assert "constraint_status" in site["properties"]

    # Non-pilot scoped lookup + ?province= lookup both resolve Al Hoceima
    scoped = client.get("/api/v1/scenarios/al_hoceima__balanced_8M_60min")
    assert scoped.status_code == 200
    sdata = scoped.json()
    assert sdata["province"] == "Al Hoceima"
    assert len(sdata["sites"]) == 2

    by_query = client.get("/api/v1/scenarios/balanced_8M_60min?province=Al Hoceima")
    assert by_query.status_code == 200
    assert by_query.json()["plan_id"] == "al_hoceima__balanced_8M_60min"


def test_scenario_not_found():
    """Non-existent plan should return 404."""
    response = client.get("/api/v1/scenarios/non_existent_plan")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# School scenarios
# ---------------------------------------------------------------------------

def test_school_scenarios_list():
    """School scenarios should return 216 plans (8 provinces * 27) with child/equity metrics."""
    response = client.get("/api/v1/school-scenarios")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] == 216
    assert len(data["plans"]) == 216
    assert all(p["demand_confidence"] == "all" for p in data["plans"])
    assert all(p["equity_group"] == "primary_age_intersection_school_eari" for p in data["plans"])


def test_school_scenarios_filter():
    """Filter school plans by province, budget, and threshold."""
    response = client.get(
        "/api/v1/school-scenarios?province=Chefchaouen&budget_mad=4000000&threshold_min=30"
    )
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] == 3
    assert {p["objective"] for p in data["plans"]} == {"efficient", "balanced", "equity_first"}

    all_tth = client.get("/api/v1/school-scenarios?budget_mad=4000000&threshold_min=30")
    assert all_tth.status_code == 200
    assert all_tth.json()["total_count"] == 24


def test_school_scenario_detail():
    """School detail should return the plan metrics and selected site GeoJSON."""
    response = client.get("/api/v1/school-scenarios/balanced_4M_30min")
    assert response.status_code == 200
    data = response.json()
    assert data["plan_id"] == "balanced_4M_30min"
    assert data["budget_mad"] == 4_000_000
    assert data["threshold_min"] == 30
    assert data["children_reached"] > 0
    assert data["equity_group"] == "primary_age_intersection_school_eari"
    assert len(data["sites"]) == 2

    scoped = client.get("/api/v1/school-scenarios/al_hoceima__balanced_4M_30min")
    assert scoped.status_code == 200
    assert scoped.json()["province"] == "Al Hoceima"
    site = data["sites"][0]
    assert site["type"] == "Feature"
    assert site["geometry"]["type"] == "Point"
    assert len(site["geometry"]["coordinates"]) == 2
    assert site["properties"]["cost_mad"] == 2_000_000
    assert site["properties"]["commune_name_fr"] is not None
    assert "constraint_status" in site["properties"]


def test_school_scenario_not_found():
    """Non-existent school plan should return 404."""
    response = client.get("/api/v1/school-scenarios/non_existent_plan")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# POST /scenarios/solve
# ---------------------------------------------------------------------------

def test_scenarios_solve_missing_matrix_returns_503():
    """POST /api/v1/scenarios/solve must return 503 when the GIS travel-time matrix
    (chefchaouen_site_douar_times.parquet) is absent — D-017 compliance check.
    The endpoint must NOT fall back to Euclidean times."""
    import os
    from pathlib import Path

    matrix_path = Path("data/interim/chefchaouen_site_douar_times.parquet")
    if matrix_path.exists():
        pytest.skip("Matrix present — skipping 503 test, run test_scenarios_solve_valid instead.")

    resp = client.post(
        "/api/v1/scenarios/solve",
        json={"budget_mad": 8_000_000, "threshold_min": 60, "objective": "balanced"},
    )
    assert resp.status_code == 503, (
        f"Expected 503 when matrix missing (D-017), got {resp.status_code}: {resp.text}"
    )
    detail = resp.json().get("detail", "")
    # Must mention the matrix / travel-time so the caller understands why
    assert any(kw in detail.lower() for kw in ("matrix", "travel", "parquet", "d-017", "503")), (
        f"503 detail should explain missing matrix, got: {detail!r}"
    )


def test_scenarios_solve_valid():
    """POST /api/v1/scenarios/solve should return a valid plan when matrix is present.
    Skipped automatically when the GIS matrix is absent (D-017)."""
    from pathlib import Path

    matrix_path = Path("data/interim/chefchaouen_site_douar_times.parquet")
    if not matrix_path.exists():
        pytest.skip("Matrix absent — 503 path tested by test_scenarios_solve_missing_matrix_returns_503.")

    resp = client.post(
        "/api/v1/scenarios/solve",
        json={"budget_mad": 8_000_000, "threshold_min": 60, "objective": "balanced"},
    )
    assert resp.status_code == 200, f"Expected 200 with matrix present, got {resp.status_code}: {resp.text}"
    data = resp.json()
    assert data["coverage_gain_pp"] >= 0, "Coverage gain cannot be negative."
    assert data["sites_selected"] >= 0
    assert isinstance(data["sites"], list)
    if data["sites_selected"] > 0:
        site = data["sites"][0]
        assert site["type"] == "Feature"
        assert site["geometry"]["type"] == "Point"
        lon, lat = site["geometry"]["coordinates"]
        # Chefchaouen province bounding box sanity check
        assert -6.5 <= lon <= -4.5, f"Site lon {lon} outside Chefchaouen range"
        assert 34.5 <= lat <= 35.5, f"Site lat {lat} outside Chefchaouen range"
        # The live solver must expose the same constraint audit as the
        # precomputed plans, and selected sites must not be excluded.
        assert "constraint_status" in site["properties"]
        assert site["properties"]["constraint_status"] not in (
            "excluded_protected_area", "excluded_flood_100yr",
        )

    # Non-pilot TTH province live solve (Al Hoceima) + unknown province 422
    tth_resp = client.post(
        "/api/v1/scenarios/solve",
        json={
            "budget_mad": 8_000_000,
            "threshold_min": 60,
            "objective": "balanced",
            "province": "Al Hoceima",
        },
    )
    assert tth_resp.status_code == 200, tth_resp.text
    tdata = tth_resp.json()
    assert tdata["province"] == "Al Hoceima"
    assert tdata["plan_id"].startswith("al_hoceima__")
    assert tdata["coverage_gain_pp"] > 0

    bad_prov = client.post(
        "/api/v1/scenarios/solve",
        json={
            "budget_mad": 8_000_000,
            "threshold_min": 60,
            "objective": "balanced",
            "province": "UnknownProvince",
        },
    )
    assert bad_prov.status_code == 422


def test_scenarios_solve_invalid_budget():
    """POST /api/v1/scenarios/solve with zero budget should be rejected (422 or 503)."""
    resp = client.post(
        "/api/v1/scenarios/solve",
        json={"budget_mad": 0, "threshold_min": 60, "objective": "efficient"},
    )
    # 422 (validation) or 503 (matrix missing) or 400 (business logic) are all acceptable
    assert resp.status_code in (400, 422, 503), (
        f"Zero budget should be rejected, got {resp.status_code}: {resp.text}"
    )


def test_scenarios_solve_invalid_objective():
    """POST /api/v1/scenarios/solve with unknown objective should return 422."""
    resp = client.post(
        "/api/v1/scenarios/solve",
        json={"budget_mad": 8_000_000, "threshold_min": 60, "objective": "unknown_objective"},
    )
    assert resp.status_code == 422, (
        f"Unknown objective should return 422 Unprocessable Entity, got {resp.status_code}"
    )


# ---------------------------------------------------------------------------
# Data quality / enrichment checks
# ---------------------------------------------------------------------------

def test_communes_have_r1_enrichment():
    """Chefchaouen communes should have R1 enrichment fields (pct_covered_60_winter etc.)."""
    resp = client.get("/api/v1/communes?province=Chefchaouen&limit=5")
    assert resp.status_code == 200
    for feat in resp.json()["features"]:
        props = feat["properties"]
        # r1_priority_rank should be populated for Chefchaouen communes
        assert "r1_priority_rank" in props, "Missing r1_priority_rank in commune properties"
        assert "pct_covered_60_winter" in props, "Missing pct_covered_60_winter in commune properties"
        # At least one should be non-null for Chefchaouen (pilot area has R1 data)
        # We only assert the field exists; nulls outside pilot area are acceptable.
        assert "mean_eari" in props, "Missing mean_eari in commune properties"
        assert "equity_intersection_douars" in props, "Missing health equity count"
        assert "school_equity_intersection_douars" in props, "Missing school equity count"


def test_douar_full_r1_fields():
    """A Chefchaouen douar with handoff data should expose all key R1 diagnostic fields."""
    # Pick a Chefchaouen douar that has r1_villages data
    resp = client.get("/api/v1/villages?province=Chefchaouen&limit=1")
    assert resp.status_code == 200
    feats = resp.json()["features"]
    assert len(feats) >= 1
    props = feats[0]["properties"]

    # Fields from r1_villages handoff
    expected_fields = [
        "time_health_winter_min",
        "isolation_score_winter",
        "isolated_flag_winter",
        "vulnerability_pct",
        "share_under_15",
        "share_60_plus",
        "primary_age_population",
        "primary_enrollment_pct",
        "rai_time_winter",
        "reasons_winter",
    ]
    for field in expected_fields:
        assert field in props, f"Expected field '{field}' not found in village properties"
    # At least the winter health time must be populated for a Chefchaouen douar
    assert props["time_health_winter_min"] is not None, (
        "time_health_winter_min should be non-null for a Chefchaouen village with R1 data"
    )


def test_non_chefchaouen_douar_regional_and_unlocated_fields():
    """Non-pilot located douars now carry full Stage 05 GIS + TTH R1 fields; unlocated ones stay null."""
    resp = client.get("/api/v1/douars?province=Al Hoceima&confidence=high&limit=1")
    assert resp.status_code == 200
    data = resp.json()
    if data["total_count"] == 0:
        pytest.skip("No located Al Hoceima douars in DB — skipping Stage 05 TTH check.")
    props = data["features"][0]["properties"]
    assert props.get("time_health_winter_min") is not None
    assert props.get("eari") is not None
    assert props.get("regional_eari_rank") is not None
    assert props.get("r1") is not None
    assert props["r1"]["m1_pred_cv"] is not None
    assert props["r1"]["m1_interval_width"] >= 0
    assert props["r1"]["prediction_source"] == "stage05_gis"

    # Unlocated non-pilot douar: no geometry, no travel time, no M1 prediction.
    resp = client.get("/api/v1/douars?province=Al Hoceima&confidence=unlocated&limit=1")
    assert resp.status_code == 200
    data = resp.json()
    if data["total_count"] == 0:
        pytest.skip("No unlocated Al Hoceima douars in DB — skipping unlocated check.")
    feat = data["features"][0]
    props = feat["properties"]
    assert feat["geometry"] is None
    assert props["confidence"] == "unlocated"
    assert props.get("time_health_winter_min") is None
    assert props.get("r1") is None

