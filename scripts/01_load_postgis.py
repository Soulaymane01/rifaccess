#!/usr/bin/env python3
"""Stage 01 (Platform) — Ingest Interim Datasets into PostGIS.

Reads the processed/interim GeoPackages, Parquet files, and CSVs produced by
the Geo and ML pipelines (stages 02–07) and loads them into PostGIS tables
with spatial indices, standard coordinate reference systems (EPSG:4326),
and string primary keys.

Tables loaded (handoff schema 1.6.0):
1. tth_communes           <- data/interim/osm/tth_communes.gpkg (or .geojson)
2. facilities_tth         <- data/interim/facilities_tth.parquet (or .geojson)
3. douars_geolocated      <- data/interim/douars_geolocated.parquet (or .geojson)
4. douars_access          <- data/interim/douars_access_<slug>.parquet (or .csv)
5. communes_access        <- data/interim/communes_access_<slug>.csv
6. r1_m1                  <- data/interim/r1_m1_<slug>.parquet / output/tables/m1_predictions.csv
7. r1_m1_tth              <- output/tables/m1_predictions_tth.csv
8. r1_villages            <- output/handoff/[<slug>/]r1_villages.csv (all TTH provinces)
9. r1_communes            <- output/handoff/[<slug>/]r1_communes.csv (all TTH provinces)
10. r2_plans              <- output/handoff/[<slug>/]r2_plans.csv (all TTH provinces)
11. r2_sites              <- output/handoff/[<slug>/]r2_sites.csv (all TTH provinces)
12. school_plans          <- output/handoff/[<slug>/]school_plans.csv (all TTH provinces)
13. school_sites          <- output/handoff/[<slug>/]school_sites.csv (all TTH provinces)

Usage:
    python scripts/01_load_postgis.py [--check] [--db URL] [--province NAME | --all-tth]
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Prevent PROJ_LIB conflicts on Windows host environments
os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, db_url  # noqa: E402
from rifaccess.scaling import (  # noqa: E402
    PILOT_SLUG,
    TTH_PROVINCES,
    province_slug,
    scoped_name,
)


def _resolve_provinces(province_arg: str | None) -> list[tuple[str, str]]:
    """Resolve CLI province selection into canonical (province_name, slug) pairs."""
    if not province_arg or province_arg.strip().lower() in {"all", "tth", "all-tth"}:
        return [(p, province_slug(p)) for p in TTH_PROVINCES]
    target = province_arg.strip().lower()
    for p in TTH_PROVINCES:
        slug = province_slug(p)
        if target in {p.lower(), slug}:
            return [(p, slug)]
    raise ValueError(
        f"Unknown province {province_arg!r}. Expected one of: {', '.join(TTH_PROVINCES)} or 'all'."
    )


def _handoff_dir(slug: str) -> Path:
    """Return handoff directory for a province (Chefchaouen keeps root output/handoff/)."""
    return OUTPUT_DIR / "handoff" if slug == PILOT_SLUG else OUTPUT_DIR / "handoff" / slug


def _scoped_plan_id(plan_id: str, slug: str) -> str:
    """Keep Chefchaouen plan_ids unprefixed; prefix other provinces to avoid PK collisions."""
    clean = str(plan_id).strip()
    return clean if slug == PILOT_SLUG else f"{slug}__{clean}"


def _normalize_douar_codes(series: pd.Series) -> pd.Series:
    return series.astype(str).str.split(".").str[0].str.strip().str.zfill(13)


def _normalize_commune_codes(series: pd.Series) -> pd.Series:
    return series.astype(str).str.split(".").str[0].str.strip()


def _concat_province_frames(frames: list[pd.DataFrame]) -> pd.DataFrame | None:
    """Concatenate per-province DataFrames while preserving columns if all are empty."""
    if not frames:
        return None
    non_empty = [f for f in frames if not f.empty]
    if non_empty:
        return pd.concat(non_empty, ignore_index=True)
    return frames[0].copy()


def _write_table(
    df: pd.DataFrame,
    table_name: str,
    engine,
    *,
    spatial: bool = True,
) -> None:
    """Write DataFrame to PostGIS (GIST-indexed when lat/lon present) or plain SQL."""
    if spatial and "lat" in df.columns and "lon" in df.columns:
        df = df.copy()
        df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
        df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
        gdf = gpd.GeoDataFrame(df, geometry=point_geometry(df), crs="EPSG:4326")
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
        return
    df.to_sql(table_name, engine, if_exists="replace", index=False)


def _add_indexes(engine, table_name: str, statements: list[str]) -> None:
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt.format(table=table_name)))


def point_geometry(df: pd.DataFrame) -> gpd.GeoSeries:
    """Build point geometry from lon/lat, keeping unlocated rows as null."""
    return gpd.GeoSeries(
        [
            Point(float(x), float(y)) if pd.notna(x) and pd.notna(y) else None
            for x, y in zip(df["lon"], df["lat"])
        ],
        index=df.index,
        crs="EPSG:4326",
    )


def check_tables_status(engine) -> dict[str, int]:
    """Return dictionary of table_name -> row_count in PostGIS."""
    expected_tables = [
        "tth_communes",
        "facilities_tth",
        "douars_geolocated",
        "douars_access",
        "communes_access",
        "r1_m1",
        "r1_m1_tth",
        "r1_villages",
        "r1_communes",
        "r2_plans",
        "r2_sites",
        "school_plans",
        "school_sites",
    ]
    status = {}
    with engine.connect() as conn:
        for tbl in expected_tables:
            exists = conn.execute(
                text(
                    "SELECT EXISTS (SELECT FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = :tbl)"
                ),
                {"tbl": tbl},
            ).scalar()
            if exists:
                count = conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar()
                status[tbl] = count
            else:
                status[tbl] = -1  # indicates table does not exist
    return status


def load_communes(engine) -> int:
    """Load 146 TTH communes into PostGIS."""
    gpkg_path = INTERIM_DIR / "osm" / "tth_communes.gpkg"
    geojson_path = INTERIM_DIR / "osm" / "tth_communes.geojson"
    path = gpkg_path if gpkg_path.exists() else geojson_path

    if not path.exists():
        print(f"  [SKIP] Communes layer not found at {path}")
        return 0

    print(f"  Loading communes from {path.name}...")
    gdf = gpd.read_file(path)
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")

    gdf["commune_code"] = gdf["commune_code"].astype(str).str.strip()
    gdf["loaded_at"] = datetime.now(timezone.utc)

    # Write to PostGIS
    gdf.to_postgis("tth_communes", engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE tth_communes ADD PRIMARY KEY (commune_code);"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_tth_communes_geom "
                "ON tth_communes USING GIST (geometry);"
            )
        )
    print(f"  -> Loaded {len(gdf)} communes with GIST spatial index.")
    return len(gdf)


def load_facilities(engine) -> int:
    """Load fused TTH facility inventory into PostGIS."""
    pq_path = INTERIM_DIR / "facilities_tth.parquet"
    geojson_path = INTERIM_DIR / "facilities_tth.geojson"
    path = pq_path if pq_path.exists() else geojson_path

    if not path.exists():
        print(f"  [SKIP] Facilities layer not found at {path}")
        return 0

    print(f"  Loading facilities from {path.name}...")
    if path.suffix == ".parquet":
        gdf = gpd.read_parquet(path)
    else:
        gdf = gpd.read_file(path)

    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")

    gdf["facility_id"] = gdf["facility_id"].astype(str)
    gdf["commune_code"] = gdf["commune_code"].astype(str)
    gdf["loaded_at"] = datetime.now(timezone.utc)

    gdf.to_postgis("facilities_tth", engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE facilities_tth ADD PRIMARY KEY (facility_id);"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_facilities_tth_geom "
                "ON facilities_tth USING GIST (geometry);"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_facilities_tth_commune "
                "ON facilities_tth (commune_code);"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_facilities_tth_type "
                "ON facilities_tth (type);"
            )
        )
    print(f"  -> Loaded {len(gdf)} facilities with spatial & attribute indices.")
    return len(gdf)


def load_douars_geolocated(engine) -> int:
    """Load 3,017 geolocated douars into PostGIS."""
    pq_path = INTERIM_DIR / "douars_geolocated.parquet"
    geojson_path = INTERIM_DIR / "douars_geolocated.geojson"
    path = pq_path if pq_path.exists() else geojson_path

    if not path.exists():
        print(f"  [SKIP] Geolocated douars layer not found at {path}")
        return 0

    print(f"  Loading geolocated douars from {path.name}...")
    if path.suffix == ".parquet":
        gdf = gpd.read_parquet(path)
    else:
        gdf = gpd.read_file(path)

    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs("EPSG:4326")

    # Empty geometries must become SQL NULL, not POINT EMPTY.
    empty_mask = gdf.geometry.notna() & gdf.geometry.is_empty
    if empty_mask.any():
        gdf.loc[empty_mask, "geometry"] = None

    gdf["douar_code"] = (
        gdf["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    )
    gdf["commune_code"] = gdf["commune_code"].astype(str)
    gdf["loaded_at"] = datetime.now(timezone.utc)

    gdf.to_postgis("douars_geolocated", engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE douars_geolocated ADD PRIMARY KEY (douar_code);"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_douars_geolocated_geom "
                "ON douars_geolocated USING GIST (geometry);"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_douars_geolocated_commune "
                "ON douars_geolocated (commune_code);"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_douars_geolocated_conf "
                "ON douars_geolocated (confidence);"
            )
        )
    print(f"  -> Loaded {len(gdf)} geolocated douars.")
    return len(gdf)


def load_douars_access(engine, provinces: list[tuple[str, str]]) -> int:
    """Load per-douar access metrics across target provinces into PostGIS."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        pq_path = INTERIM_DIR / f"douars_access_{slug}.parquet"
        csv_path = INTERIM_DIR / f"douars_access_{slug}.csv"
        path = pq_path if pq_path.exists() else csv_path
        if not path.exists():
            print(f"  [SKIP] Access metrics table not found for {prov_name} at {path}")
            continue
        df = (
            pd.read_parquet(path)
            if path.suffix == ".parquet"
            else pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
        )
        df["province"] = df.get("province", prov_name)
        df["province"] = df["province"].fillna(prov_name).astype(str)
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print("  [SKIP] No douars_access tables found.")
        return 0

    df_all["douar_code"] = _normalize_douar_codes(df_all["douar_code"])
    df_all["commune_code"] = _normalize_commune_codes(df_all["commune_code"])
    df_all["loaded_at"] = datetime.now(timezone.utc)

    table_name = "douars_access"
    if "geometry" in df_all.columns:
        gdf = gpd.GeoDataFrame(df_all, geometry="geometry", crs="EPSG:4326")
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        _add_indexes(
            engine,
            table_name,
            ["CREATE INDEX IF NOT EXISTS idx_{table}_geom ON {table} USING GIST (geometry);"],
        )
    else:
        df_all.to_sql(table_name, engine, if_exists="replace", index=False)

    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (douar_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_commune ON {table} (commune_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_province ON {table} (province);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_iso_win ON {table} (isolation_score_winter_moderate);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} access records across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def load_communes_access(engine, provinces: list[tuple[str, str]]) -> int:
    """Load commune-level ranking and access aggregations across target provinces."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        csv_path = INTERIM_DIR / f"communes_access_{slug}.csv"
        tbl_path = OUTPUT_DIR / "tables" / f"{slug}_commune_ranking.csv"
        path = csv_path if csv_path.exists() else tbl_path
        if not path.exists():
            print(f"  [SKIP] Commune ranking table not found for {prov_name} at {path}")
            continue
        df = pd.read_csv(path, dtype={"commune_code": str})
        df["province"] = prov_name
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print("  [SKIP] No communes_access tables found.")
        return 0

    df_all["commune_code"] = _normalize_commune_codes(df_all["commune_code"])
    df_all["loaded_at"] = datetime.now(timezone.utc)

    table_name = "communes_access"
    df_all.to_sql(table_name, engine, if_exists="replace", index=False)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (commune_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_province ON {table} (province);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_rank ON {table} (priority_rank);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} commune rankings across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def load_r1_m1(engine, provinces: list[tuple[str, str]]) -> int:
    """Load M1 CV predictions into r1_m1 (pilot table when Chefchaouen/multi-province)."""
    frames: list[pd.DataFrame] = []
    if len(provinces) > 1 or provinces[0][1] == PILOT_SLUG:
        # Preserve the 792-row Chefchaouen pilot CV table in r1_m1; full 3,017 TTH sits in r1_m1_tth.
        pq_path = INTERIM_DIR / f"r1_m1_{PILOT_SLUG}.parquet"
        csv_fallback = OUTPUT_DIR / "tables" / "m1_predictions.csv"
        path = pq_path if pq_path.exists() else csv_fallback
        if path.exists():
            df = (
                pd.read_parquet(path)
                if path.suffix == ".parquet"
                else pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
            )
            df["province"] = "Chefchaouen"
            frames.append(df)
    else:
        prov_name, slug = provinces[0]
        pq_path = INTERIM_DIR / f"r1_m1_{slug}.parquet"
        if pq_path.exists():
            df = pd.read_parquet(pq_path)
            df["province"] = prov_name
            frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print("  [INFO] Optional R1 M1 table not present (can be loaded later).")
        return 0

    df_all["douar_code"] = _normalize_douar_codes(df_all["douar_code"])
    df_all["commune_code"] = _normalize_commune_codes(df_all["commune_code"])
    df_all["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_m1"
    _write_table(df_all, table_name, engine, spatial=True)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (douar_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_commune ON {table} (commune_code);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} R1 M1 predictions into {table_name}.")
    return len(df_all)


def load_m1_tth_predictions(engine) -> int:
    """Load regional M1 predictions for all 3,017 TTH douars into r1_m1_tth."""
    path = OUTPUT_DIR / "tables" / "m1_predictions_tth.csv"
    if not path.exists():
        print(f"  [SKIP] Regional M1 predictions not found at {path}")
        return 0

    print(f"  Loading regional M1 predictions from {path.name}...")
    df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
    df["douar_code"] = _normalize_douar_codes(df["douar_code"])
    df["commune_code"] = _normalize_commune_codes(df["commune_code"])
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_m1_tth"
    _write_table(df, table_name, engine, spatial=True)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (douar_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_commune ON {table} (commune_code);",
        ],
    )
    print(f"  -> Loaded {len(df)} regional M1 predictions into {table_name}.")
    return len(df)


def load_r1_villages(engine, provinces: list[tuple[str, str]]) -> int:
    """Load R1 villages diagnosis handoff across target provinces into PostGIS."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        path = _handoff_dir(slug) / "r1_villages.csv"
        if not path.exists():
            print(f"  [SKIP] R1 villages handoff not found for {prov_name} at {path}")
            continue
        df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
        df["province"] = df.get("province", prov_name)
        df["province"] = df["province"].fillna(prov_name).astype(str)
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print("  [SKIP] No R1 villages handoff files found.")
        return 0

    df_all["douar_code"] = _normalize_douar_codes(df_all["douar_code"])
    df_all["commune_code"] = _normalize_commune_codes(df_all["commune_code"])
    # Unlocated douars must never receive synthetic coordinates.
    if "geolocation_confidence" in df_all.columns:
        unloc = df_all["geolocation_confidence"].astype(str).str.lower() == "unlocated"
        df_all.loc[unloc, ["lat", "lon"]] = float("nan")

    # Preserve province-scoped ranks from CSV and add TTH-wide regional ranks.
    if "eari" in df_all.columns:
        df_all["regional_eari_rank"] = (
            df_all["eari"].rank(method="min", ascending=False).astype("Int64")
        )
    if "isolation_score_winter" in df_all.columns:
        df_all["regional_isolation_rank"] = (
            df_all["isolation_score_winter"].rank(method="min", ascending=False).astype("Int64")
        )
    if "school_eari" in df_all.columns:
        df_all["regional_school_eari_rank"] = (
            df_all["school_eari"].rank(method="min", ascending=False).astype("Int64")
        )
    df_all["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_villages"
    _write_table(df_all, table_name, engine, spatial=True)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (douar_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_commune ON {table} (commune_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_province ON {table} (province);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_iso_win ON {table} (isolation_score_winter);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_eari ON {table} (eari);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} R1 villages records across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def load_r1_communes(engine, provinces: list[tuple[str, str]]) -> int:
    """Load R1 communes handoff tables across target provinces into PostGIS."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        path = _handoff_dir(slug) / "r1_communes.csv"
        if not path.exists():
            print(f"  [SKIP] R1 communes handoff not found for {prov_name} at {path}")
            continue
        df = pd.read_csv(path, dtype={"commune_code": str})
        df["province"] = prov_name
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print("  [SKIP] No R1 communes handoff files found.")
        return 0

    df_all["commune_code"] = _normalize_commune_codes(df_all["commune_code"])
    if "mean_eari" in df_all.columns:
        df_all["regional_priority_rank"] = (
            df_all["mean_eari"].rank(method="min", ascending=False).astype("Int64")
        )
    df_all["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_communes"
    df_all.to_sql(table_name, engine, if_exists="replace", index=False)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (commune_code);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_province ON {table} (province);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_rank ON {table} (r1_priority_rank);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_reg_rank ON {table} (regional_priority_rank);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} R1 commune records across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def _load_plans_table(
    engine,
    provinces: list[tuple[str, str]],
    *,
    filename: str,
    table_name: str,
    label: str,
) -> int:
    """Load health or school R2 plans across target provinces with collision-free plan_ids."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        handoff_path = _handoff_dir(slug) / filename
        table_fallback = OUTPUT_DIR / "tables" / scoped_name(Path(filename).stem, slug)
        table_fallback = table_fallback.with_suffix(".csv")
        target = handoff_path if handoff_path.exists() else table_fallback
        if not target.exists():
            print(f"  [SKIP] {label} not found for {prov_name} at {target}")
            continue
        df = pd.read_csv(target)
        df["province"] = prov_name
        df["base_plan_id"] = df["plan_id"].astype(str).str.strip()
        df["plan_id"] = df["base_plan_id"].map(lambda pid: _scoped_plan_id(pid, slug))
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print(f"  [SKIP] No {label} files found.")
        return 0

    df_all["loaded_at"] = datetime.now(timezone.utc)
    df_all.to_sql(table_name, engine, if_exists="replace", index=False)
    _add_indexes(
        engine,
        table_name,
        [
            "ALTER TABLE {table} ADD PRIMARY KEY (plan_id);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_province ON {table} (province);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_base_id ON {table} (province, base_plan_id);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_budget ON {table} (budget_mad);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_threshold ON {table} (threshold_min);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_obj ON {table} (objective);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} {label} across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def _load_sites_table(
    engine,
    provinces: list[tuple[str, str]],
    *,
    filename: str,
    table_name: str,
    label: str,
) -> int:
    """Load selected R2 health or school sites across target provinces."""
    frames: list[pd.DataFrame] = []
    for prov_name, slug in provinces:
        handoff_path = _handoff_dir(slug) / filename
        table_fallback = OUTPUT_DIR / "tables" / scoped_name(Path(filename).stem, slug)
        table_fallback = table_fallback.with_suffix(".csv")
        target = handoff_path if handoff_path.exists() else table_fallback
        if not target.exists():
            print(f"  [SKIP] {label} not found for {prov_name} at {target}")
            continue
        df = pd.read_csv(target, dtype={"commune_code": str, "plan_id": str, "site_id": str})
        df["province"] = prov_name
        df["base_plan_id"] = df["plan_id"].astype(str).str.strip()
        df["plan_id"] = df["base_plan_id"].map(lambda pid: _scoped_plan_id(pid, slug))
        if not df.empty:
            df["commune_code"] = _normalize_commune_codes(df["commune_code"])
        frames.append(df)

    df_all = _concat_province_frames(frames)
    if df_all is None:
        print(f"  [SKIP] No {label} files found.")
        return 0

    df_all["loaded_at"] = datetime.now(timezone.utc)
    _write_table(df_all, table_name, engine, spatial=True)
    _add_indexes(
        engine,
        table_name,
        [
            "CREATE INDEX IF NOT EXISTS idx_{table}_plan ON {table} (plan_id);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_site ON {table} (site_id);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_prov_plan ON {table} (province, plan_id);",
            "CREATE INDEX IF NOT EXISTS idx_{table}_prov_site ON {table} (province, site_id);",
        ],
    )
    print(f"  -> Loaded {len(df_all)} {label} across {len(frames)} province(s) into {table_name}.")
    return len(df_all)


def load_r2_plans(engine, provinces: list[tuple[str, str]]) -> int:
    """Load R2 optimization scenarios across target provinces into PostGIS."""
    return _load_plans_table(
        engine, provinces, filename="r2_plans.csv", table_name="r2_plans", label="R2 investment plans"
    )


def load_r2_sites(engine, provinces: list[tuple[str, str]]) -> int:
    """Load R2 scenario candidate site selections across target provinces into PostGIS."""
    return _load_sites_table(
        engine, provinces, filename="r2_sites.csv", table_name="r2_sites", label="R2 selected sites"
    )


def load_school_plans(engine, provinces: list[tuple[str, str]]) -> int:
    """Load primary-school R2 scenarios across target provinces into PostGIS."""
    return _load_plans_table(
        engine, provinces, filename="school_plans.csv", table_name="school_plans", label="school plans"
    )


def load_school_sites(engine, provinces: list[tuple[str, str]]) -> int:
    """Load selected primary-school sites across target provinces into PostGIS."""
    return _load_sites_table(
        engine, provinces, filename="school_sites.csv", table_name="school_sites", label="school selected sites"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=None, help="PostgreSQL connection URL override")
    parser.add_argument("--check", action="store_true", help="Check current DB status and exit")
    parser.add_argument(
        "--province",
        default=None,
        help="Optional single province name or slug (default: load all 8 TTH provinces)",
    )
    parser.add_argument(
        "--all-tth",
        action="store_true",
        help="Load all 8 TTH provinces (default when --province is omitted)",
    )
    args = parser.parse_args()

    try:
        provinces = _resolve_provinces(None if args.all_tth else args.province)
    except ValueError as exc:
        print(f"[ERROR] {exc}")
        return 1

    connection_url = args.db or db_url()
    print(f"Connecting to database at: {connection_url.split('@')[-1]}")

    try:
        engine = create_engine(connection_url)
        with engine.connect() as conn:
            # Enable PostGIS extension if not already enabled
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
            postgis_version = conn.execute(text("SELECT PostGIS_Version();")).scalar()
            print(f"Connected to PostgreSQL with PostGIS version: {postgis_version}")
    except Exception as exc:
        print(f"\n[ERROR] Failed to connect to PostGIS: {exc}")
        print("Make sure Docker container is running: make db-up (or docker compose up -d)")
        return 1

    if args.check:
        print("\nChecking PostGIS table status:")
        status = check_tables_status(engine)
        for tbl, count in status.items():
            state = f"{count:,} rows" if count >= 0 else "NOT FOUND"
            print(f"  {tbl:25s}: {state}")
        return 0

    scope_label = "all 8 TTH provinces" if len(provinces) > 1 else provinces[0][0]
    print(f"\nBeginning PostGIS ingestion ({scope_label})...")
    t0 = time.time()
    counts = {
        "communes": load_communes(engine),
        "facilities": load_facilities(engine),
        "douars_geolocated": load_douars_geolocated(engine),
        "douars_access": load_douars_access(engine, provinces),
        "communes_access": load_communes_access(engine, provinces),
        "r1_m1": load_r1_m1(engine, provinces),
        "r1_m1_tth": load_m1_tth_predictions(engine),
        "r1_villages": load_r1_villages(engine, provinces),
        "r1_communes": load_r1_communes(engine, provinces),
        "r2_plans": load_r2_plans(engine, provinces),
        "r2_sites": load_r2_sites(engine, provinces),
        "school_plans": load_school_plans(engine, provinces),
        "school_sites": load_school_sites(engine, provinces),
    }

    elapsed = time.time() - t0
    print(f"\n[SUCCESS] PostGIS load completed in {elapsed:.2f}s.")
    print("Summary of loaded records:")
    for key, count in counts.items():
        print(f"  - {key:20s}: {count}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
