"""Security, cryptographic anti-poisoning, and zero-fallback integrity tests."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from rifaccess.config import INTERIM_DIR, RAW_DIR, ROOT
from rifaccess.integrity import (
    DataIntegrityError,
    safe_path_under,
    validate_access_table,
    validate_coordinates_df,
    validate_douars_table,
    validate_geo_interim_outputs,
    validate_site_constraints_table,
    verify_raw_integrity,
)


def _write_manifest(manifest_path: Path, rows: list[dict[str, object]]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["key", "name", "tier", "url", "path", "bytes", "sha256", "status", "license", "downloaded_at", "note"]
    with manifest_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            full = {k: "" for k in fieldnames}
            full.update(row)
            writer.writerow(full)


def _valid_douars_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "douar_code": ["D001", "D002", "D003"],
            "commune_code": ["01", "01", "02"],
            "province_fr": ["Chefchaouen", "Tanger-Assilah", "Chefchaouen"],
            "population": [120, 350, 80],
            "households": [24, 70, 16],
            "confidence": ["high", "high", "unlocated"],
            "geolocation_method": ["osm_exact_ar", "hcp_official_xy", "unlocated"],
            "lat": [35.12, 35.68, np.nan],
            "lon": [-5.25, -5.85, np.nan],
        }
    )


def _valid_access_df() -> pd.DataFrame:
    df = pd.DataFrame(
        {
            "douar_code": ["D001", "D003"],
            "confidence": ["high", "unlocated"],
            "walk_carrossable_summer_min": [5.0, np.nan],
            "walk_carrossable_winter_moderate_min": [6.5, np.nan],
            "walk_carrossable_winter_severe_min": [9.0, np.nan],
            "time_road_summer_min": [10.0, np.nan],
            "time_road_winter_moderate_min": [13.0, np.nan],
            "time_road_winter_severe_min": [18.0, np.nan],
            "time_primary_school_summer_min": [12.0, np.nan],
            "time_primary_school_winter_moderate_min": [15.0, np.nan],
            "time_primary_school_winter_severe_min": [21.0, np.nan],
            "time_college_summer_min": [25.0, np.nan],
            "time_college_winter_moderate_min": [32.0, np.nan],
            "time_college_winter_severe_min": [45.0, np.nan],
            "time_health_centre_summer_min": [18.0, np.nan],
            "time_health_centre_winter_moderate_min": [23.0, np.nan],
            "time_health_centre_winter_severe_min": [34.0, np.nan],
            "time_hospital_summer_min": [45.0, np.nan],
            "time_hospital_winter_moderate_min": [58.0, np.nan],
            "time_hospital_winter_severe_min": [80.0, np.nan],
        }
    )
    return df


def test_safe_path_blocks_traversal_and_null_bytes(tmp_path: Path) -> None:
    allowed = tmp_path / "data" / "raw"
    allowed.mkdir(parents=True)
    ok = safe_path_under("hcp/douars.xlsx", allowed)
    assert ok == (allowed / "hcp" / "douars.xlsx").resolve()

    with pytest.raises(DataIntegrityError):
        safe_path_under("../outside.csv", allowed)
    with pytest.raises(DataIntegrityError):
        safe_path_under("hcp/../../outside.csv", allowed)
    with pytest.raises(DataIntegrityError):
        safe_path_under(str(tmp_path / "outside.csv"), allowed)
    with pytest.raises(DataIntegrityError):
        safe_path_under("hcp/bad\x00.xlsx", allowed)


def test_sha256_anti_poisoning_detects_single_byte_tamper(tmp_path: Path) -> None:
    raw_dir = tmp_path / "data" / "raw"
    sample = raw_dir / "hcp" / "sample.csv"
    sample.parent.mkdir(parents=True)
    payload = b"douar_code,pop\nD001,100\n"
    sample.write_bytes(payload)

    manifest = raw_dir / "MANIFEST.csv"
    _write_manifest(
        manifest,
        [
            {
                "key": "sample_csv",
                "path": "data/raw/hcp/sample.csv",
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        ],
    )

    res = verify_raw_integrity(root=tmp_path, manifest_path=manifest, local_manifest_path=None, required_keys={"sample_csv"})
    assert res[0]["status"] == "VERIFIED"

    # Same byte size, 1-byte poison -> must trigger HASH_MISMATCH
    sample.write_bytes(b"douar_code,pop\nD001,900\n")
    with pytest.raises(DataIntegrityError, match="HASH_MISMATCH"):
        verify_raw_integrity(root=tmp_path, manifest_path=manifest, local_manifest_path=None, required_keys={"sample_csv"})

    # Different byte size -> must trigger SIZE_MISMATCH
    sample.write_bytes(payload + b"extra")
    with pytest.raises(DataIntegrityError, match="SIZE_MISMATCH"):
        verify_raw_integrity(root=tmp_path, manifest_path=manifest, local_manifest_path=None, required_keys={"sample_csv"})


def test_coordinate_validator_rejects_null_island_and_out_of_bounds() -> None:
    ok_df = pd.DataFrame(
        {"lon": [-5.25, np.nan], "lat": [35.12, np.nan], "confidence": ["high", "unlocated"]}
    )
    validate_coordinates_df(ok_df, status_col="confidence")

    with pytest.raises(DataIntegrityError, match="Null-Island"):
        validate_coordinates_df(pd.DataFrame({"lon": [0.0], "lat": [0.0]}))

    with pytest.raises(DataIntegrityError, match="outside TTH bounds"):
        validate_coordinates_df(pd.DataFrame({"lon": [-10.0], "lat": [35.1]}))

    with pytest.raises(DataIntegrityError, match="outside TTH bounds"):
        validate_coordinates_df(pd.DataFrame({"lon": [-5.2], "lat": [30.0]}))

    with pytest.raises(DataIntegrityError, match="only one"):
        validate_coordinates_df(pd.DataFrame({"lon": [-5.2], "lat": [np.nan]}))

    with pytest.raises(DataIntegrityError, match="fallback coordinates"):
        validate_coordinates_df(
            pd.DataFrame({"lon": [-5.2], "lat": [35.1], "confidence": ["unlocated"]}),
            status_col="confidence",
        )


def test_douars_validator_rejects_fallbacks_duplicates_and_scope_leakage() -> None:
    validate_douars_table(_valid_douars_df())

    dup = _valid_douars_df()
    dup.loc[1, "douar_code"] = "D001"
    with pytest.raises(DataIntegrityError, match="duplicate"):
        validate_douars_table(dup)

    fb = _valid_douars_df()
    fb.loc[0, "geolocation_method"] = "commune_interior_fallback"
    with pytest.raises(DataIntegrityError, match="commune_interior_fallback"):
        validate_douars_table(fb)

    low = _valid_douars_df()
    low.loc[0, "confidence"] = "low"
    with pytest.raises(DataIntegrityError, match="confidence"):
        validate_douars_table(low)

    leak = _valid_douars_df()
    leak.loc[1, "province_fr"] = "Chefchaouen"
    with pytest.raises(DataIntegrityError, match="Tanger-Assilah"):
        validate_douars_table(leak)

    neg = _valid_douars_df()
    neg.loc[0, "population"] = -5
    with pytest.raises(DataIntegrityError, match="negative population"):
        validate_douars_table(neg)


def test_access_and_site_validators_reject_inversions_and_imputed_unlocated() -> None:
    validate_access_table(_valid_access_df())

    inverted = _valid_access_df()
    inverted.loc[0, "time_road_winter_moderate_min"] = 5.0  # < summer 10.0
    with pytest.raises(DataIntegrityError, match="monotonicity"):
        validate_access_table(inverted)

    imputed_unloc = _valid_access_df()
    imputed_unloc.loc[1, "time_road_summer_min"] = 42.0
    with pytest.raises(DataIntegrityError, match="unlocated"):
        validate_access_table(imputed_unloc)

    bad_sites = pd.DataFrame(
        {
            "site_id": ["M2-0001"],
            "commune_code": ["0105"],
            "lon": [-5.1],
            "lat": [35.1],
            "in_protected_area_osm": [False],
            "in_forest_osm": [False],
            "near_river_100m": [False],
            "flood_zone_100yr_jrc": [False],
            "flood_zone_500yr_jrc": [False],
        }
    )
    with pytest.raises(DataIntegrityError, match="does not match"):
        validate_site_constraints_table(bad_sites, expected_site_ids={"M2-0001", "M2-0002"})


@pytest.mark.skipif(
    not (RAW_DIR / "osm" / "morocco-latest.osm.pbf").exists(),
    reason="Raw dataset downloads are not present in this environment.",
)
def test_live_raw_sha256_integrity() -> None:
    results = verify_raw_integrity(ROOT)
    verified_keys = {k for r in results if r["status"] == "VERIFIED" for k in r["keys"]}  # type: ignore[attr-defined]
    assert "osm_maroc_pbf" in verified_keys
    assert "hcp_xy_douars_tanger_assilah" in verified_keys
    assert "hcp_xy_tanger_assilah" in verified_keys
    # The manifest grows as new raw sources are registered. Every path listed in
    # it must still verify byte-for-byte; the historical baseline (25 files) is
    # only a floor so a truncated manifest cannot silently pass.
    unverified = [r for r in results if r["status"] != "VERIFIED"]
    assert not unverified, f"Unverified raw entries: {unverified}"
    assert len(verified_keys) >= 25


@pytest.mark.skipif(
    not (INTERIM_DIR / "douars_geolocated.parquet").exists(),
    reason="Interim Geo datasets are not present in this environment.",
)
def test_live_geo_interim_integrity() -> None:
    summary = validate_geo_interim_outputs()
    assert summary["tth_communes"] == 146
    assert summary["douars_geolocated"] == 3017
    assert summary["facilities_tth"] == 1502
    assert summary["douars_access_chefchaouen"] == 792
    assert summary["chefchaouen_site_douar_times"] == 296380
    assert summary["candidate_sites_constraints_chefchaouen"] == 511
    assert summary["primary_schools_official_chefchaouen"] == 151
    assert summary["douars_access_chefchaouen_official_schools"] == 792
    assert summary["health_facility_capacity_chefchaouen"] == 73
