"""Read-only cryptographic integrity, path-confinement, and schema validation.

Security & Anti-Poisoning Design Principles
-------------------------------------------
1. **Strictly read-only**: No function in this module ever writes, clips, imputes,
   or alters any dataset file or DataFrame. Every check either passes or raises
   ``DataIntegrityError``.
2. **Zero fallbacks & zero dummy data**: Synthetic methods (e.g.
   ``commune_interior_fallback``, ``commune_centroid``, ``dummy``, ``synthetic``),
   ``"low"`` confidence tiers, Null-Island ``(0.0, 0.0)`` coordinates, and
   out-of-scope provincial leaks are rejected immediately. Explicit ``unlocated``
   rows must keep ``NaN`` / ``None`` coordinates and ``NaN`` travel times.
3. **Path-traversal defense**: All manifest and dataset paths are verified via
   ``safe_path_under()`` before opening.
"""

from __future__ import annotations

import csv
import hashlib
import os
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, ROOT

TTH_LON_BOUNDS: tuple[float, float] = (-6.6, -3.6)
TTH_LAT_BOUNDS: tuple[float, float] = (34.4, 36.0)

FORBIDDEN_FALLBACK_METHODS: frozenset[str] = frozenset(
    {
        "commune_interior_fallback",
        "commune_centroid",
        "commune_centre",
        "commune_village",
        "commune_polygon",
        "synthetic",
        "dummy",
        "random",
        "interpolated",
    }
)

REQUIRED_GEO_RAW_KEYS: frozenset[str] = frozenset(
    {
        "hcp_rgph_communes",
        "hcp_douars",
        "health_hospitals_2025",
        "health_essp_2025",
        "health_primary_2024",
        "healthsites_ma_geojson",
        "hot_health_parquet",
        "education_primary_2026",
        "education_college_2026",
        "hot_education_parquet",
        "jrc_flood_rp100",
        "jrc_flood_rp500",
        "osm_maroc_pbf",
        "dem_tiles_N34_00_W004_00",
        "dem_tiles_N34_00_W005_00",
        "dem_tiles_N34_00_W006_00",
        "dem_tiles_N34_00_W007_00",
        "dem_tiles_N35_00_W004_00",
        "dem_tiles_N35_00_W005_00",
        "dem_tiles_N35_00_W006_00",
        "dem_tiles_N35_00_W007_00",
    }
)


class DataIntegrityError(RuntimeError):
    """Raised when cryptographic, path, coordinate, schema, or fallback checks fail."""


def safe_path_under(candidate: Path | str, allowed_root: Path) -> Path:
    """Resolve *candidate* relative to *allowed_root* while blocking path traversal.

    Rejects empty strings, null bytes, explicit ``..`` traversal segments, and any
    resolved path escaping *allowed_root*.
    """
    raw_str = str(candidate).strip()
    if not raw_str:
        raise DataIntegrityError("Empty path is not permitted.")
    if "\x00" in raw_str:
        raise DataIntegrityError("Null byte detected in path.")

    cand_path = Path(raw_str)
    if ".." in cand_path.parts:
        raise DataIntegrityError(f"Path traversal segment '..' blocked: {raw_str!r}")

    root_resolved = allowed_root.resolve()
    target = cand_path if cand_path.is_absolute() else (allowed_root / cand_path)
    resolved = target.resolve()

    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise DataIntegrityError(
            f"Path {raw_str!r} escapes allowed root {root_resolved}."
        ) from exc
    return resolved


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Return lowercase streaming SHA-256 hex digest for *path*."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_manifest_raw_relpath(row: dict[str, str], default_subdir: str = "") -> str:
    """Extract a path relative to ``data/raw/`` from a manifest CSV row."""
    raw_path = (row.get("path") or "").strip()
    if raw_path:
        norm = raw_path.replace("\\", "/")
        if norm.startswith("data/raw/"):
            return norm[len("data/raw/") :]
        return norm
    filename = (row.get("filename") or "").strip()
    if filename:
        if default_subdir:
            return f"{default_subdir}/{filename}"
        return filename
    raise DataIntegrityError(f"Manifest row {row.get('key', '<unknown>')} lacks path/filename.")


def verify_raw_integrity(
    root: Path = ROOT,
    manifest_path: Path | None = None,
    local_manifest_path: Path | None = None,
    *,
    require_all_manifest: bool = False,
    required_keys: Iterable[str] | None = None,
) -> list[dict[str, object]]:
    """Verify byte sizes and SHA-256 checksums of raw files against manifests.

    Parameters
    ----------
    root:
        Repository root containing ``data/raw/``.
    manifest_path:
        Optional override path to ``MANIFEST.csv`` (defaults to ``root/data/raw/MANIFEST.csv``).
    local_manifest_path:
        Optional override path to ``MANIFEST_LOCAL.csv`` (defaults to
        ``root/data/raw/data_supp/MANIFEST_LOCAL.csv``). When present, entries
        register local supplementary files and authorized rolling-source snapshots
        (such as ``osm_maroc_pbf``) without discarding the main manifest expectation.
    require_all_manifest:
        If True, raise ``DataIntegrityError`` if any manifest entry is missing from disk.
    required_keys:
        Keys that MUST exist on disk and pass SHA-256 verification. Defaults to
        ``REQUIRED_GEO_RAW_KEYS`` when verifying default repository ``ROOT``, or empty
        when verifying a custom manifest test directory unless explicitly provided.
    """
    raw_root = (root / "data" / "raw").resolve()
    m_path = manifest_path or (raw_root / "MANIFEST.csv")
    if not m_path.exists():
        raise DataIntegrityError(f"Missing primary raw manifest: {m_path}")

    l_path = (
        local_manifest_path
        if local_manifest_path is not None
        else (raw_root / "data_supp" / "MANIFEST_LOCAL.csv")
    )

    if required_keys is None:
        req_set = set(REQUIRED_GEO_RAW_KEYS) if manifest_path is None and root.resolve() == ROOT.resolve() else set()
    else:
        req_set = set(required_keys)

    # Track authorized (bytes, sha256) pairs keyed by normalized raw path.
    # This ensures two manifests referencing the same file (e.g. Geofabrik rolling PBF)
    # allow only explicitly attested digests, while any unattested digest fails immediately.
    entries_by_relpath: dict[str, dict[str, object]] = {}

    def _register_row(row: dict[str, str], default_subdir: str = "") -> None:
        key = (row.get("key") or "").strip()
        if not key:
            raise DataIntegrityError("Manifest contains a row with an empty 'key'.")
        rel = _normalize_manifest_raw_relpath(row, default_subdir=default_subdir)
        resolved = safe_path_under(rel, raw_root)
        rel_posix = resolved.relative_to(raw_root).as_posix()

        try:
            expected_bytes = int((row.get("bytes") or "").strip())
        except ValueError as exc:
            raise DataIntegrityError(f"Invalid byte size for manifest key {key!r}: {row.get('bytes')!r}") from exc

        expected_sha = (row.get("sha256") or "").strip().lower()
        if len(expected_sha) != 64 or any(c not in "0123456789abcdef" for c in expected_sha):
            raise DataIntegrityError(f"Invalid SHA-256 hex digest for manifest key {key!r}.")

        slot = entries_by_relpath.setdefault(
            rel_posix,
            {
                "keys": [],
                "path": resolved,
                "rel_path": f"data/raw/{rel_posix}",
                "allowed": set(),  # set[(bytes, sha256)]
            },
        )
        if key not in slot["keys"]:  # type: ignore[operator]
            slot["keys"].append(key)  # type: ignore[attr-defined]
        slot["allowed"].add((expected_bytes, expected_sha))  # type: ignore[attr-defined]

    with m_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            _register_row(row)

    if l_path is not None and l_path.exists():
        with l_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                _register_row(row, default_subdir="data_supp")

    results: list[dict[str, object]] = []
    failures: list[str] = []

    for rel_posix in sorted(entries_by_relpath):
        entry = entries_by_relpath[rel_posix]
        keys: list[str] = entry["keys"]  # type: ignore[assignment]
        primary_key = keys[0]
        path: Path = entry["path"]  # type: ignore[assignment]
        allowed: set[tuple[int, str]] = entry["allowed"]  # type: ignore[assignment]
        is_required = any(k in req_set for k in keys)

        if not path.exists():
            status = "MISSING_REQUIRED" if (is_required or require_all_manifest) else "MISSING_OPTIONAL"
            if status == "MISSING_REQUIRED":
                failures.append(f"MISSING_REQUIRED {primary_key} ({entry['rel_path']})")
            results.append(
                {
                    "key": primary_key,
                    "keys": keys,
                    "path": entry["rel_path"],
                    "status": status,
                    "bytes": 0,
                    "sha256": None,
                }
            )
            continue

        actual_bytes = path.stat().st_size
        actual_sha = sha256_file(path)
        if (actual_bytes, actual_sha) in allowed:
            results.append(
                {
                    "key": primary_key,
                    "keys": keys,
                    "path": entry["rel_path"],
                    "status": "VERIFIED",
                    "bytes": actual_bytes,
                    "sha256": actual_sha,
                }
            )
        else:
            expected_sizes = sorted({b for b, _ in allowed})
            if actual_bytes not in expected_sizes:
                reason = f"SIZE_MISMATCH {primary_key} ({entry['rel_path']}): got {actual_bytes}, expected {expected_sizes}"
                status = "SIZE_MISMATCH"
            else:
                reason = f"HASH_MISMATCH {primary_key} ({entry['rel_path']}): got {actual_sha}, expected {sorted(h for _, h in allowed)}"
                status = "HASH_MISMATCH"
            failures.append(reason)
            results.append(
                {
                    "key": primary_key,
                    "keys": keys,
                    "path": entry["rel_path"],
                    "status": status,
                    "bytes": actual_bytes,
                    "sha256": actual_sha,
                }
            )

    if failures:
        raise DataIntegrityError(
            "Raw integrity verification failed:\n - " + "\n - ".join(failures)
        )
    return results


def _assert_unique_key(series: pd.Series, key_name: str, dataset_name: str) -> None:
    """Assert non-null, non-empty, strictly unique primary keys."""
    if series.isna().any():
        n_null = int(series.isna().sum())
        raise DataIntegrityError(f"{dataset_name}: {n_null} null values in primary key {key_name!r}.")
    as_str = series.astype(str).str.strip()
    if (as_str == "").any():
        raise DataIntegrityError(f"{dataset_name}: blank strings found in primary key {key_name!r}.")
    if not as_str.is_unique:
        dup_count = int(as_str.duplicated().sum())
        raise DataIntegrityError(f"{dataset_name}: {dup_count} duplicate values in primary key {key_name!r}.")


def _assert_no_forbidden_methods(series: pd.Series, col_name: str, dataset_name: str) -> None:
    """Reject any method string containing banned synthetic/centroid fallback names."""
    vals = series.dropna().astype(str).str.lower()
    for banned in FORBIDDEN_FALLBACK_METHODS:
        hits = vals[vals.str.contains(banned, regex=False)]
        if not hits.empty:
            raise DataIntegrityError(
                f"{dataset_name}: forbidden fallback method {banned!r} found in column {col_name!r} ({len(hits)} rows)."
            )


def validate_coordinates_df(
    df: pd.DataFrame,
    *,
    lon_col: str = "lon",
    lat_col: str = "lat",
    status_col: str | None = None,
    unlocated_values: set[str] | frozenset[str] = frozenset({"unlocated"}),
    dataset_name: str = "dataset",
    lon_bounds: tuple[float, float] = TTH_LON_BOUNDS,
    lat_bounds: tuple[float, float] = TTH_LAT_BOUNDS,
) -> None:
    """Read-only verification of lon/lat pairs, Null-Island defense, and TTH bounds."""
    for col in (lon_col, lat_col):
        if col not in df.columns:
            raise DataIntegrityError(f"{dataset_name}: missing coordinate column {col!r}.")

    lon = pd.to_numeric(df[lon_col], errors="raise")
    lat = pd.to_numeric(df[lat_col], errors="raise")

    half_null = lon.isna() ^ lat.isna()
    if half_null.any():
        raise DataIntegrityError(
            f"{dataset_name}: {int(half_null.sum())} rows have only one of ({lon_col}, {lat_col}) populated."
        )

    if status_col is not None:
        if status_col not in df.columns:
            raise DataIntegrityError(f"{dataset_name}: missing status column {status_col!r}.")
        status = df[status_col].astype(str)
        is_unlocated = status.isin(unlocated_values)
        if is_unlocated.any() and (lon[is_unlocated].notna().any() or lat[is_unlocated].notna().any()):
            raise DataIntegrityError(
                f"{dataset_name}: unlocated rows contain non-null fallback coordinates."
            )
        located_mask = ~is_unlocated
        if located_mask.any() and (lon[located_mask].isna().any() or lat[located_mask].isna().any()):
            raise DataIntegrityError(
                f"{dataset_name}: located rows are missing coordinates."
            )

    present = lon.notna() & lat.notna()
    if not present.any():
        return

    lon_p = lon[present]
    lat_p = lat[present]
    if not (np.isfinite(lon_p).all() and np.isfinite(lat_p).all()):
        raise DataIntegrityError(f"{dataset_name}: non-finite (inf/-inf) coordinates detected.")

    zero_zero = (lon_p.abs() < 1e-6) & (lat_p.abs() < 1e-6)
    if zero_zero.any():
        raise DataIntegrityError(
            f"{dataset_name}: {int(zero_zero.sum())} Null-Island (0.0, 0.0) coordinates detected."
        )

    out_lon = (lon_p < lon_bounds[0]) | (lon_p > lon_bounds[1])
    out_lat = (lat_p < lat_bounds[0]) | (lat_p > lat_bounds[1])
    if out_lon.any() or out_lat.any():
        bad_n = int((out_lon | out_lat).sum())
        raise DataIntegrityError(
            f"{dataset_name}: {bad_n} coordinates outside TTH bounds lon={lon_bounds}, lat={lat_bounds}."
        )


def validate_douars_table(df: pd.DataFrame) -> None:
    """Validate Stage 03 geolocated douars schema, zero-fallback rules, and provincial scope."""
    name = "douars_geolocated"
    required = {"douar_code", "commune_code", "province_fr", "population", "households", "confidence", "geolocation_method", "lat", "lon"}
    missing = required - set(df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    _assert_unique_key(df["douar_code"], "douar_code", name)
    _assert_no_forbidden_methods(df["geolocation_method"], "geolocation_method", name)

    conf_vals = set(df["confidence"].dropna().astype(str))
    bad_conf = conf_vals - {"high", "medium", "unlocated"}
    if bad_conf:
        raise DataIntegrityError(f"{name}: unexpected confidence tiers {sorted(bad_conf)}.")

    unloc_conf = df["confidence"].astype(str) == "unlocated"
    unloc_meth = df["geolocation_method"].astype(str) == "unlocated"
    if not (unloc_conf == unloc_meth).all():
        raise DataIntegrityError(f"{name}: confidence=='unlocated' disagrees with geolocation_method=='unlocated'.")

    hcp_mask = df["geolocation_method"].astype(str) == "hcp_official_xy"
    if hcp_mask.any():
        outside = df.loc[hcp_mask, "province_fr"].astype(str) != "Tanger-Assilah"
        if outside.any():
            raise DataIntegrityError(
                f"{name}: hcp_official_xy leaked outside Tanger-Assilah ({int(outside.sum())} rows)."
            )

    if (pd.to_numeric(df["population"], errors="raise") < 0).any():
        raise DataIntegrityError(f"{name}: negative population detected.")
    if (pd.to_numeric(df["households"], errors="raise") < 0).any():
        raise DataIntegrityError(f"{name}: negative households detected.")

    validate_coordinates_df(df, status_col="confidence", unlocated_values={"unlocated"}, dataset_name=name)


def validate_facilities_table(gdf_or_df: pd.DataFrame) -> None:
    """Validate Stage 02/03 TTH facilities table without altering geometry."""
    name = "facilities_tth"
    required = {"facility_id", "commune_code", "province", "source", "confidence"}
    missing = required - set(gdf_or_df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    _assert_unique_key(gdf_or_df["facility_id"], "facility_id", name)
    _assert_no_forbidden_methods(gdf_or_df["source"], "source", name)

    if "geometry" not in gdf_or_df.columns:
        raise DataIntegrityError(f"{name}: missing 'geometry' column.")

    is_unloc_src = gdf_or_df["source"].astype(str).str.endswith(":unlocated")
    geom_is_na = gdf_or_df["geometry"].isna()
    if not (is_unloc_src == geom_is_na).all():
        raise DataIntegrityError(
            f"{name}: mismatch between ':unlocated' source tag and null geometry."
        )

    conf = pd.to_numeric(gdf_or_df["confidence"], errors="raise")
    if (conf[is_unloc_src] != 0.0).any():
        raise DataIntegrityError(f"{name}: unlocated facilities must have confidence == 0.0.")
    if (conf[~is_unloc_src] <= 0.0).any():
        raise DataIntegrityError(f"{name}: located facilities must have positive confidence.")

    located = gdf_or_df.loc[~geom_is_na]
    if not located.empty:
        pts = located["geometry"].representative_point()
        coord_df = pd.DataFrame({"lon": pts.x.to_numpy(), "lat": pts.y.to_numpy()})
        validate_coordinates_df(coord_df, dataset_name=name)


def validate_access_table(
    df: pd.DataFrame,
    *,
    status_series: pd.Series | None = None,
    time_triplets: Iterable[tuple[str, str, str]] | None = None,
    dataset_name: str = "access_table",
) -> None:
    """Validate Stage 05/05c access travel times: bounds, NaN on unlocated, seasonal monotonicity."""
    if "douar_code" not in df.columns:
        raise DataIntegrityError(f"{dataset_name}: missing 'douar_code' column.")
    _assert_unique_key(df["douar_code"], "douar_code", dataset_name)

    if status_series is None:
        if "confidence" not in df.columns:
            raise DataIntegrityError(f"{dataset_name}: missing 'confidence' column and no external status provided.")
        status = df["confidence"].astype(str)
    else:
        status = status_series.astype(str)

    if len(status) != len(df):
        raise DataIntegrityError(f"{dataset_name}: status length {len(status)} != rows {len(df)}.")

    is_unlocated = status == "unlocated"

    if time_triplets is None:
        triplets: list[tuple[str, str, str]] = [
            ("walk_carrossable_summer_min", "walk_carrossable_winter_moderate_min", "walk_carrossable_winter_severe_min"),
            ("time_road_summer_min", "time_road_winter_moderate_min", "time_road_winter_severe_min"),
            ("time_primary_school_summer_min", "time_primary_school_winter_moderate_min", "time_primary_school_winter_severe_min"),
            ("time_college_summer_min", "time_college_winter_moderate_min", "time_college_winter_severe_min"),
            ("time_health_centre_summer_min", "time_health_centre_winter_moderate_min", "time_health_centre_winter_severe_min"),
            ("time_hospital_summer_min", "time_hospital_winter_moderate_min", "time_hospital_winter_severe_min"),
        ]
    else:
        triplets = list(time_triplets)

    for s_col, wm_col, ws_col in triplets:
        for col in (s_col, wm_col, ws_col):
            if col not in df.columns:
                raise DataIntegrityError(f"{dataset_name}: missing travel-time column {col!r}.")
            vals = pd.to_numeric(df[col], errors="raise")
            if is_unlocated.any() and vals[is_unlocated].notna().any():
                raise DataIntegrityError(
                    f"{dataset_name}: unlocated douars have non-null travel times in {col!r}."
                )
            loc_vals = vals[~is_unlocated]
            if loc_vals.isna().any():
                raise DataIntegrityError(
                    f"{dataset_name}: located douars have missing travel times in {col!r}."
                )
            if not np.isfinite(loc_vals).all():
                raise DataIntegrityError(f"{dataset_name}: non-finite values in {col!r}.")
            if ((loc_vals < 0.0) | (loc_vals >= 1440.0)).any():
                raise DataIntegrityError(
                    f"{dataset_name}: travel times out of bounds [0, 1440) min in {col!r}."
                )

        s_vals = pd.to_numeric(df.loc[~is_unlocated, s_col], errors="raise")
        wm_vals = pd.to_numeric(df.loc[~is_unlocated, wm_col], errors="raise")
        ws_vals = pd.to_numeric(df.loc[~is_unlocated, ws_col], errors="raise")
        if (wm_vals < s_vals - 1e-6).any():
            raise DataIntegrityError(
                f"{dataset_name}: seasonal monotonicity violated ({wm_col} < {s_col})."
            )
        if (ws_vals < wm_vals - 1e-6).any():
            raise DataIntegrityError(
                f"{dataset_name}: seasonal monotonicity violated ({ws_col} < {wm_col})."
            )


def validate_site_douar_matrix(
    df: pd.DataFrame,
    *,
    expected_site_ids: set[str] | None = None,
    expected_located_douar_codes: set[str] | None = None,
    dataset_name: str = "site_douar_times",
) -> None:
    """Validate Stage 05b site-douar travel-time matrix."""
    name = dataset_name
    required = {"site_id", "douar_code", "time_winter_min", "time_summer_min"}
    missing = required - set(df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    if df[["site_id", "douar_code"]].isna().any().any():
        raise DataIntegrityError(f"{name}: null site_id or douar_code found.")
    if df.duplicated(subset=["site_id", "douar_code"]).any():
        raise DataIntegrityError(f"{name}: duplicate (site_id, douar_code) pairs found.")

    for col in ("time_summer_min", "time_winter_min"):
        vals = pd.to_numeric(df[col], errors="raise")
        if vals.isna().any() or not np.isfinite(vals).all():
            raise DataIntegrityError(f"{name}: missing or non-finite values in {col!r}.")
        if ((vals < 0.0) | (vals >= 1440.0)).any():
            raise DataIntegrityError(f"{name}: out-of-bounds values in {col!r}.")

    if (df["time_winter_min"] < df["time_summer_min"] - 1e-6).any():
        raise DataIntegrityError(f"{name}: time_winter_min < time_summer_min found.")

    if expected_site_ids is not None:
        actual_sites = set(df["site_id"].astype(str))
        if actual_sites != expected_site_ids:
            raise DataIntegrityError(
                f"{name}: site_id set mismatch vs expected candidate sites ({len(actual_sites)} vs {len(expected_site_ids)})."
            )

    if expected_located_douar_codes is not None:
        actual_douars = set(df["douar_code"].astype(str))
        if actual_douars != expected_located_douar_codes:
            raise DataIntegrityError(
                f"{name}: douar_code set mismatch vs located douars ({len(actual_douars)} vs {len(expected_located_douar_codes)})."
            )


def validate_site_constraints_table(
    df: pd.DataFrame,
    *,
    expected_site_ids: set[str] | None = None,
    dataset_name: str = "candidate_sites_constraints",
) -> None:
    """Validate Stage 05c candidate site physical and JRC flood constraint table."""
    name = dataset_name
    required = {
        "site_id",
        "commune_code",
        "lon",
        "lat",
        "in_protected_area_osm",
        "in_forest_osm",
        "near_river_100m",
        "flood_zone_100yr_jrc",
        "flood_zone_500yr_jrc",
    }
    missing = required - set(df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    _assert_unique_key(df["site_id"], "site_id", name)
    validate_coordinates_df(df, dataset_name=name)

    if expected_site_ids is not None and set(df["site_id"].astype(str)) != expected_site_ids:
        raise DataIntegrityError(
            f"{name}: site_id set does not match expected {len(expected_site_ids)} sites."
        )


def validate_official_schools_table(
    df: pd.DataFrame, *, dataset_name: str = "primary_schools_official"
) -> None:
    """Validate Stage 05c MENPS primary schools register (strictly non-invented capacity)."""
    name = dataset_name
    required = {"school_id", "commune_code", "lat", "lon", "classrooms", "teachers", "students", "geocode_method", "confidence"}
    missing = required - set(df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    _assert_unique_key(df["school_id"], "school_id", name)
    _assert_no_forbidden_methods(df["geocode_method"], "geocode_method", name)

    conf_vals = set(df["confidence"].dropna().astype(str))
    bad_conf = conf_vals - {"high", "medium", "unlocated"}
    if bad_conf:
        raise DataIntegrityError(f"{name}: unexpected confidence tiers {sorted(bad_conf)}.")

    validate_coordinates_df(df, status_col="confidence", unlocated_values={"unlocated"}, dataset_name=name)

    for col in ("classrooms", "teachers", "students"):
        vals = pd.to_numeric(df[col], errors="coerce")
        if vals.notna().any() and (vals.dropna() < 0).any():
            raise DataIntegrityError(f"{name}: negative capacity values in {col!r}.")


def validate_health_capacity_table(
    df: pd.DataFrame, *, dataset_name: str = "health_facility_capacity"
) -> None:
    """Validate Stage 05c health capacity table."""
    name = dataset_name
    required = {"facility_id", "commune_code", "beds", "staff", "source"}
    missing = required - set(df.columns)
    if missing:
        raise DataIntegrityError(f"{name}: missing columns {sorted(missing)}.")

    _assert_unique_key(df["facility_id"], "facility_id", name)
    _assert_no_forbidden_methods(df["source"], "source", name)
    for col in ("beds", "staff"):
        vals = pd.to_numeric(df[col], errors="coerce")
        if vals.notna().any() and (vals.dropna() < 0).any():
            raise DataIntegrityError(f"{name}: negative values in {col!r}.")


TTH_PROVINCE_SLUGS: tuple[str, ...] = (
    "al_hoceima",
    "chefchaouen",
    "fahs-anjra",
    "larache",
    "mdiq-fnideq",
    "ouezzane",
    "tanger-assilah",
    "tétouan",
)


def province_to_slug(province_name: str) -> str:
    """Convert a province name (or slug) to the canonical Geo file slug."""
    return province_name.strip().lower().replace(" ", "_").replace("'", "")


def _load_expected_site_ids(
    slug: str, interim_dir: Path, output_dir: Path
) -> set[str] | None:
    """Resolve authoritative candidate site_id set for *slug* without hardcoding a single province."""
    candidates = [
        output_dir / "tables" / f"m2_suitability_sites_{slug}.csv",
        interim_dir / f"candidate_sites_{slug}_scored.parquet",
    ]
    if slug == "chefchaouen":
        candidates.append(output_dir / "tables" / "m2_suitability_sites.csv")

    for path in candidates:
        if not path.exists():
            continue
        df = pd.read_parquet(path) if path.suffix.lower() == ".parquet" else pd.read_csv(path)
        _assert_unique_key(df["site_id"], "site_id", path.stem)
        return set(df["site_id"].astype(str))
    return None


def validate_geo_interim_outputs(
    interim_dir: Path = INTERIM_DIR,
    output_dir: Path = OUTPUT_DIR,
    *,
    slugs: Iterable[str] | None = None,
) -> dict[str, int]:
    """Run read-only schema, coordinate, PK, and zero-fallback audit across Geo interim outputs."""
    os.environ.pop("PROJ_LIB", None)
    os.environ.pop("PROJ_DATA", None)
    import geopandas as gpd

    target_slugs = tuple(slugs) if slugs is not None else ("chefchaouen",)
    summary: dict[str, int] = {}

    communes_path = interim_dir / "osm" / "tth_communes.gpkg"
    douars_path = interim_dir / "douars_geolocated.parquet"
    fac_path = interim_dir / "facilities_tth.parquet"
    for p in (communes_path, douars_path, fac_path):
        if not p.exists():
            raise DataIntegrityError(f"Missing required regional artifact for interim audit: {p}")

    communes = gpd.read_file(communes_path)
    _assert_unique_key(communes["commune_code"], "commune_code", "tth_communes")
    if communes["geometry"].isna().any():
        raise DataIntegrityError("tth_communes: null commune boundary geometry found.")
    summary["tth_communes"] = len(communes)

    douars = pd.read_parquet(douars_path)
    validate_douars_table(douars)
    summary["douars_geolocated"] = len(douars)

    facilities = gpd.read_parquet(fac_path)
    validate_facilities_table(facilities)
    summary["facilities_tth"] = len(facilities)

    for slug in target_slugs:
        acc_path = interim_dir / f"douars_access_{slug}.parquet"
        sdt_path = interim_dir / f"{slug}_site_douar_times.parquet"
        const_path = interim_dir / f"candidate_sites_constraints_{slug}.csv"
        sch_path = interim_dir / f"primary_schools_official_{slug}.csv"
        sch_acc_path = interim_dir / f"douars_access_{slug}_official_schools.parquet"
        hcap_path = interim_dir / f"health_facility_capacity_{slug}.csv"

        required_paths = [acc_path, sdt_path, const_path, sch_path, sch_acc_path, hcap_path]
        for p in required_paths:
            if not p.exists():
                raise DataIntegrityError(f"Missing required artifact for interim audit ({slug}): {p}")

        acc = pd.read_parquet(acc_path)
        validate_douars_table(acc)
        validate_access_table(acc, dataset_name=f"douars_access_{slug}")
        summary[f"douars_access_{slug}"] = len(acc)

        expected_sites = _load_expected_site_ids(slug, interim_dir, output_dir)
        if expected_sites is None:
            raise DataIntegrityError(f"Missing candidate site reference file for {slug!r}.")

        located_douars = set(acc.loc[acc["confidence"] != "unlocated", "douar_code"].astype(str))

        sdt = pd.read_parquet(sdt_path)
        validate_site_douar_matrix(
            sdt,
            expected_site_ids=expected_sites,
            expected_located_douar_codes=located_douars,
            dataset_name=f"{slug}_site_douar_times",
        )
        summary[f"{slug}_site_douar_times"] = len(sdt)

        constraints = pd.read_csv(const_path, dtype={"commune_code": str, "site_id": str})
        validate_site_constraints_table(
            constraints,
            expected_site_ids=expected_sites,
            dataset_name=f"candidate_sites_constraints_{slug}",
        )
        summary[f"candidate_sites_constraints_{slug}"] = len(constraints)

        schools = pd.read_csv(sch_path, dtype={"commune_code": str, "school_id": str})
        validate_official_schools_table(schools, dataset_name=f"primary_schools_official_{slug}")
        summary[f"primary_schools_official_{slug}"] = len(schools)

        sch_acc = pd.read_parquet(sch_acc_path)
        aligned = acc[["douar_code", "confidence"]].merge(sch_acc, on="douar_code", how="inner", validate="one_to_one")
        if len(aligned) != len(acc):
            raise DataIntegrityError(
                f"douars_access_{slug}_official_schools: douar_code set mismatch vs douars_access_{slug}."
            )
        validate_access_table(
            aligned,
            status_series=aligned["confidence"],
            time_triplets=[
                (
                    "time_primary_school_summer_min",
                    "time_primary_school_winter_moderate_min",
                    "time_primary_school_winter_severe_min",
                )
            ],
            dataset_name=f"douars_access_{slug}_official_schools",
        )
        summary[f"douars_access_{slug}_official_schools"] = len(sch_acc)

        hcap = pd.read_csv(hcap_path, dtype={"commune_code": str, "facility_id": str})
        validate_health_capacity_table(hcap, dataset_name=f"health_facility_capacity_{slug}")
        summary[f"health_facility_capacity_{slug}"] = len(hcap)

    return summary


def validate_all_tth_interim_outputs(
    interim_dir: Path = INTERIM_DIR,
    output_dir: Path = OUTPUT_DIR,
) -> dict[str, int]:
    """Run read-only integrity audit across all 8 TTH provinces."""
    return validate_geo_interim_outputs(interim_dir, output_dir, slugs=TTH_PROVINCE_SLUGS)
