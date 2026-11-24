"""Integration and functional tests for RifAccess FastAPI backend."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.main import app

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
    assert feat["geometry"]["type"] == "Point"
    assert len(feat["geometry"]["coordinates"]) == 2
    props = feat["properties"]
    assert "douar_code" in props
    assert "commune_code" in props
    assert props["confidence"] in ("high", "medium", "low")
    assert 0.40 <= props["confidence_score"] <= 1.0


def test_douars_filter_by_province_and_confidence():
    """Filter douars by province and confidence tier."""
    response = client.get("/api/v1/douars?province=Chefchaouen&confidence=high&limit=5")
    assert response.status_code == 200
    data = response.json()
    assert data["total_count"] > 0
    for feat in data["features"]:
        assert feat["properties"]["province_fr"].lower() == "chefchaouen"
        assert feat["properties"]["confidence"] == "high"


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
        assert feat["geometry"]["type"] == "Point"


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
