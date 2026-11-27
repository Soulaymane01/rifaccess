#!/usr/bin/env python3
"""Stage 01 (Platform) — Ingest Interim Datasets into PostGIS.

Reads the processed/interim GeoPackages, Parquet files, and CSVs produced by
the Geo and ML pipelines (stages 02–07) and loads them into PostGIS tables
with spatial indices, standard coordinate reference systems (EPSG:4326),
and string primary keys.

Tables loaded (handoff schema 1.5.0):
1. tth_communes           <- data/interim/osm/tth_communes.gpkg (or .geojson)
2. facilities_tth         <- data/interim/facilities_tth.parquet (or .geojson)
3. douars_geolocated      <- data/interim/douars_geolocated.parquet (or .geojson)
4. douars_access          <- data/interim/douars_access_chefchaouen.parquet (or .csv)
5. communes_access        <- data/interim/communes_access_chefchaouen.csv
6. r1_m1                  <- data/interim/r1_m1_chefchaouen.parquet (optional)
7. r1_m1_tth              <- output/tables/m1_predictions_tth.csv
8. r1_villages            <- output/handoff/r1_villages.csv
9. r1_communes            <- output/handoff/r1_communes.csv
10. r2_plans              <- output/handoff/r2_plans.csv
11. r2_sites              <- output/handoff/r2_sites.csv
12. school_plans          <- output/handoff/school_plans.csv
13. school_sites          <- output/handoff/school_sites.csv

Usage:
    python scripts/01_load_postgis.py [--check] [--db URL]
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
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, db_url  # noqa: E402


def _points_from_xy_nullable(df: pd.DataFrame) -> gpd.GeoSeries:
    """Create EPSG:4326 Point geometries, returning SQL NULL (None) where lat/lon is missing."""
    valid = df["lon"].notna() & df["lat"].notna()
    series = gpd.GeoSeries(
        gpd.points_from_xy(df["lon"], df["lat"]),
        index=df.index,
        crs="EPSG:4326",
    )
    return series.where(valid, None)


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

    # Ensure any empty geometries are stored as SQL NULL rather than POINT EMPTY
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


def load_douars_access(engine, province: str = "chefchaouen") -> int:
    """Load per-douar access metrics into PostGIS."""
    pq_path = INTERIM_DIR / f"douars_access_{province}.parquet"
    csv_path = INTERIM_DIR / f"douars_access_{province}.csv"
    path = pq_path if pq_path.exists() else csv_path

    if not path.exists():
        print(f"  [SKIP] Access metrics table not found at {path}")
        return 0

    print(f"  Loading douar access metrics from {path.name}...")
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})

    df["douar_code"] = (
        df["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    )
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    # Convert geometry column to PostGIS format if it exists as WKT or Shapely
    table_name = "douars_access"
    if "geometry" in df.columns:
        gdf = gpd.GeoDataFrame(df, geometry="geometry", crs="EPSG:4326")
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (douar_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_commune "
                f"ON {table_name} (commune_code);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_iso_win "
                f"ON {table_name} (isolation_score_winter_moderate);"
            )
        )
    print(f"  -> Loaded {len(df)} access records into {table_name}.")
    return len(df)


def load_communes_access(engine, province: str = "chefchaouen") -> int:
    """Load commune-level ranking and access aggregations into PostGIS."""
    csv_path = INTERIM_DIR / f"communes_access_{province}.csv"
    tbl_path = OUTPUT_DIR / "tables" / f"{province}_commune_ranking.csv"
    path = csv_path if csv_path.exists() else tbl_path

    if not path.exists():
        print(f"  [SKIP] Commune ranking table not found at {path}")
        return 0

    print(f"  Loading commune access rankings from {path.name}...")
    df = pd.read_csv(path, dtype={"commune_code": str})
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "communes_access"
    df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (commune_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_rank "
                f"ON {table_name} (priority_rank);"
            )
        )
    print(f"  -> Loaded {len(df)} commune rankings into {table_name}.")
    return len(df)


def load_r1_m1(engine, province: str = "chefchaouen") -> int:
    """Load M1 model out-of-fold predictions into PostGIS if available."""
    pq_path = INTERIM_DIR / f"r1_m1_chefchaouen.parquet"
    csv_fallback = OUTPUT_DIR / "tables" / "m1_predictions.csv"
    path = pq_path if pq_path.exists() else csv_fallback

    if not path.exists():
        print(f"  [INFO] Optional R1 M1 table not present at {path} (can be loaded later).")
        return 0

    print(f"  Loading R1 M1 estimates from {path.name}...")
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    else:
        df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})

    df["douar_code"] = (
        df["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    )
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_m1"
    if "lat" in df.columns and "lon" in df.columns:
        gdf = gpd.GeoDataFrame(
            df,
            geometry=_points_from_xy_nullable(df),
            crs="EPSG:4326",
        )
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (douar_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_commune "
                f"ON {table_name} (commune_code);"
            )
        )
    print(f"  -> Loaded {len(df)} R1 M1 predictions into {table_name}.")
    return len(df)


def load_m1_tth_predictions(engine) -> int:
    """Load regional M1 predictions for all 3,017 TTH douars into r1_m1_tth."""
    path = OUTPUT_DIR / "tables" / "m1_predictions_tth.csv"
    if not path.exists():
        print(f"  [SKIP] Regional M1 predictions not found at {path}")
        return 0

    print(f"  Loading regional M1 predictions from {path.name}...")
    df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
    df["douar_code"] = (
        df["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    )
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_m1_tth"
    if "lat" in df.columns and "lon" in df.columns:
        gdf = gpd.GeoDataFrame(
            df,
            geometry=_points_from_xy_nullable(df),
            crs="EPSG:4326",
        )
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (douar_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_commune "
                f"ON {table_name} (commune_code);"
            )
        )
    print(f"  -> Loaded {len(df)} regional M1 predictions into {table_name}.")
    return len(df)


def load_r1_villages(engine) -> int:
    """Load R1 villages diagnosis handoff into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "r1_villages.csv"
    if not path.exists():
        print(f"  [SKIP] R1 villages handoff not found at {path}")
        return 0

    print(f"  Loading R1 villages handoff from {path.name}...")
    df = pd.read_csv(path, dtype={"douar_code": str, "commune_code": str})
    df["douar_code"] = (
        df["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    )
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_villages"
    if "lat" in df.columns and "lon" in df.columns:
        gdf = gpd.GeoDataFrame(
            df,
            geometry=_points_from_xy_nullable(df),
            crs="EPSG:4326",
        )
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (douar_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_commune "
                f"ON {table_name} (commune_code);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_iso_win "
                f"ON {table_name} (isolation_score_winter);"
            )
        )
    print(f"  -> Loaded {len(df)} R1 villages records into {table_name}.")
    return len(df)


def load_r1_communes(engine) -> int:
    """Load R1 communes handoff table into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "r1_communes.csv"
    if not path.exists():
        print(f"  [SKIP] R1 communes handoff not found at {path}")
        return 0

    print(f"  Loading R1 communes handoff from {path.name}...")
    df = pd.read_csv(path, dtype={"commune_code": str})
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r1_communes"
    df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (commune_code);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_rank "
                f"ON {table_name} (r1_priority_rank);"
            )
        )
    print(f"  -> Loaded {len(df)} R1 commune records into {table_name}.")
    return len(df)


def load_r2_plans(engine) -> int:
    """Load R2 optimization scenarios into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "r2_plans.csv"
    fallback = OUTPUT_DIR / "tables" / "r2_plans.csv"
    target = path if path.exists() else fallback

    if not target.exists():
        print(f"  [SKIP] R2 plans table not found at {target}")
        return 0

    print(f"  Loading R2 plans from {target.name}...")
    df = pd.read_csv(target)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r2_plans"
    df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (plan_id);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_budget "
                f"ON {table_name} (budget_mad);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_threshold "
                f"ON {table_name} (threshold_min);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_obj "
                f"ON {table_name} (objective);"
            )
        )
    print(f"  -> Loaded {len(df)} R2 investment plans into {table_name}.")
    return len(df)


def load_r2_sites(engine) -> int:
    """Load R2 scenario candidate site selections into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "r2_sites.csv"
    fallback = OUTPUT_DIR / "tables" / "r2_sites.csv"
    target = path if path.exists() else fallback

    if not target.exists():
        print(f"  [SKIP] R2 sites table not found at {target}")
        return 0

    print(f"  Loading R2 selected sites from {target.name}...")
    df = pd.read_csv(target, dtype={"commune_code": str})
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "r2_sites"
    if "lat" in df.columns and "lon" in df.columns:
        gdf = gpd.GeoDataFrame(
            df,
            geometry=_points_from_xy_nullable(df),
            crs="EPSG:4326",
        )
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_plan "
                f"ON {table_name} (plan_id);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_site "
                f"ON {table_name} (site_id);"
            )
        )
    print(f"  -> Loaded {len(df)} R2 selected sites into {table_name}.")
    return len(df)


def load_school_plans(engine) -> int:
    """Load primary-school R2 scenarios into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "school_plans.csv"
    fallback = OUTPUT_DIR / "tables" / "school_plans.csv"
    target = path if path.exists() else fallback

    if not target.exists():
        print(f"  [SKIP] School plans table not found at {target}")
        return 0

    print(f"  Loading school plans from {target.name}...")
    df = pd.read_csv(target)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "school_plans"
    df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table_name} ADD PRIMARY KEY (plan_id);"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_budget "
                f"ON {table_name} (budget_mad);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_threshold "
                f"ON {table_name} (threshold_min);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_obj "
                f"ON {table_name} (objective);"
            )
        )
    print(f"  -> Loaded {len(df)} school plans into {table_name}.")
    return len(df)


def load_school_sites(engine) -> int:
    """Load selected primary-school sites into PostGIS."""
    path = OUTPUT_DIR / "handoff" / "school_sites.csv"
    fallback = OUTPUT_DIR / "tables" / "school_sites.csv"
    target = path if path.exists() else fallback

    if not target.exists():
        print(f"  [SKIP] School sites table not found at {target}")
        return 0

    print(f"  Loading school selected sites from {target.name}...")
    df = pd.read_csv(target, dtype={"commune_code": str})
    df["commune_code"] = df["commune_code"].astype(str)
    df["loaded_at"] = datetime.now(timezone.utc)

    table_name = "school_sites"
    if "lat" in df.columns and "lon" in df.columns:
        gdf = gpd.GeoDataFrame(
            df,
            geometry=_points_from_xy_nullable(df),
            crs="EPSG:4326",
        )
        gdf.to_postgis(table_name, engine, if_exists="replace", index=False)
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS idx_{table_name}_geom "
                    f"ON {table_name} USING GIST (geometry);"
                )
            )
    else:
        df.to_sql(table_name, engine, if_exists="replace", index=False)

    with engine.begin() as conn:
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_plan "
                f"ON {table_name} (plan_id);"
            )
        )
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS idx_{table_name}_site "
                f"ON {table_name} (site_id);"
            )
        )
    print(f"  -> Loaded {len(df)} school selected sites into {table_name}.")
    return len(df)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=None, help="PostgreSQL connection URL override")
    parser.add_argument("--check", action="store_true", help="Check current DB status and exit")
    parser.add_argument("--province", default="chefchaouen", help="Target province slug")
    args = parser.parse_args()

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

    print("\nBeginning PostGIS ingestion...")
    t0 = time.time()
    counts = {
        "communes": load_communes(engine),
        "facilities": load_facilities(engine),
        "douars_geolocated": load_douars_geolocated(engine),
        "douars_access": load_douars_access(engine, province=args.province),
        "communes_access": load_communes_access(engine, province=args.province),
        "r1_m1": load_r1_m1(engine, province=args.province),
        "r1_m1_tth": load_m1_tth_predictions(engine),
        "r1_villages": load_r1_villages(engine),
        "r1_communes": load_r1_communes(engine),
        "r2_plans": load_r2_plans(engine),
        "r2_sites": load_r2_sites(engine),
        "school_plans": load_school_plans(engine),
        "school_sites": load_school_sites(engine),
    }

    elapsed = time.time() - t0
    print(f"\n[SUCCESS] PostGIS load completed in {elapsed:.2f}s.")
    print("Summary of loaded records:")
    for key, count in counts.items():
        print(f"  - {key:20s}: {count}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
