#!/usr/bin/env python3
"""Stage 06 — Feature store for the Chefchaouen pilot.

Builds one row per douar with:
- terrain (from the cost-surface outputs)
- population and vulnerability (from HCP)
- road access (HCP distances and OSM-derived distances)
- spatial context (population within 5/10/15 km, commune context)
- confidence in the douar location
- the R1 targets (access times, E2SFCA, isolation score)

The target used by M1 is `time_health_centre_winter_moderate_min`.
Direct service-distance columns (`dist_health_centre_km`, etc.) are kept in
the table for analysis but are excluded from the M1 feature sets.

Outputs
-------
data/interim/features_chefchaouen.parquet
output/tables/feature_dictionary.csv
output/tables/features_summary.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR  # noqa: E402

TARGET = "time_health_centre_winter_moderate_min"
METRIC_CRS = "EPSG:32630"


def normalize_code(series: pd.Series) -> pd.Series:
    """HCP douar codes are 12–13 digits; normalize to 13 digits as strings."""
    return normalize_douar_code(series)


def add_spatial_context(df: pd.DataFrame) -> pd.DataFrame:
    """Population in 5/10/15 km, distance to commune centroid, commune context.

    Spatial context is computed only for douars with real coordinates. Unlocated
    douars keep ``NaN`` context; no synthetic point is substituted.
    """
    out = df.copy()
    located = out["lat"].notna() & out["lon"].notna()
    for radius_km in (5, 10, 15):
        out[f"population_{radius_km}km"] = np.nan
    out["dist_commune_centroid_km"] = np.nan

    if located.any():
        points = gpd.GeoDataFrame(
            out.loc[located, ["douar_code", "commune_code", "population", "lat", "lon"]].copy(),
            geometry=gpd.points_from_xy(out.loc[located, "lon"], out.loc[located, "lat"]),
            crs="EPSG:4326",
        ).to_crs(METRIC_CRS)
        coords = np.column_stack([points.geometry.x, points.geometry.y])
        tree = cKDTree(coords)
        pop = out.loc[located, "population"].to_numpy()

        for radius_km in (5, 10, 15):
            idx = tree.query_ball_point(coords, r=radius_km * 1000.0)
            out.loc[located, f"population_{radius_km}km"] = [
                float(pop[np.asarray(ii)].sum()) for ii in idx
            ]

    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    communes["commune_code"] = communes["commune_code"].astype(str)
    communes_m = communes.to_crs(METRIC_CRS)
    cent = communes_m.geometry.representative_point()
    cent_df = pd.DataFrame(
        {
            "commune_code": communes_m["commune_code"].to_numpy(),
            "centroid_x": cent.x.to_numpy(),
            "centroid_y": cent.y.to_numpy(),
            "commune_area_km2": (communes_m.geometry.area / 1e6).to_numpy(),
        }
    )
    cent_map = dict(zip(cent_df["commune_code"], zip(cent_df["centroid_x"], cent_df["centroid_y"])))
    area_map = dict(zip(cent_df["commune_code"], cent_df["commune_area_km2"]))

    if located.any():
        cx = out.loc[located, "commune_code"].map(lambda c: cent_map.get(c, (np.nan, np.nan))[0]).to_numpy()
        cy = out.loc[located, "commune_code"].map(lambda c: cent_map.get(c, (np.nan, np.nan))[1]).to_numpy()
        out.loc[located, "dist_commune_centroid_km"] = (
            np.hypot(coords[:, 0] - cx, coords[:, 1] - cy) / 1000.0
        )
    out["commune_area_km2"] = out["commune_code"].map(area_map)

    commune_pop = out.groupby("commune_code")["population"].sum()
    commune_n = out.groupby("commune_code").size()
    out["commune_population"] = out["commune_code"].map(commune_pop)
    out["commune_douar_count"] = out["commune_code"].map(commune_n)
    return out


def main() -> None:
    access = pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen.parquet")
    access["douar_code"] = normalize_code(access["douar_code"])
    access["commune_code"] = access["commune_code"].astype(str)

    terrain = pd.read_csv(
        INTERIM_DIR / "douars_chefchaouen_terrain.csv", dtype={"douar_code": str}
    )
    terrain["douar_code"] = normalize_code(terrain["douar_code"])
    terrain_cols = [
        "douar_code", "elevation_m", "slope_rise_run", "slope_pct",
        "cost_summer_spm", "cost_winter_mod_spm", "cost_winter_sev_spm",
        "walk_speed_summer_kmh",
    ]
    df = access.merge(terrain[terrain_cols], on="douar_code", how="left", validate="one_to_one")

    # Missing HCP indicators are informative: the smallest douars are often
    # suppressed for confidentiality and are also the most remote.
    df["hcp_missing"] = df["share_under_15"].isna().astype(int)

    # Confidence and geolocation method as categorical indicators.
    df = pd.concat(
        [
            df,
            pd.get_dummies(df["confidence"], prefix="conf", dtype=int),
            pd.get_dummies(df["geolocation_method"], prefix="geo", dtype=int),
        ],
        axis=1,
    )

    df = add_spatial_context(df)

    # Keep the target and a compact analysis table.
    if TARGET not in df.columns:
        raise KeyError(f"Target {TARGET} not found in access table")

    df.to_parquet(INTERIM_DIR / "features_chefchaouen.parquet", index=False)
    df.to_csv(INTERIM_DIR / "features_chefchaouen.csv", index=False, encoding="utf-8-sig")

    feature_groups = {
        "terrain": [
            "elevation_m", "slope_rise_run", "slope_pct",
            "cost_summer_spm", "cost_winter_mod_spm", "cost_winter_sev_spm",
            "walk_speed_summer_kmh",
        ],
        "population": [
            "population", "households", "share_under_15", "share_60_plus",
            "pop_15_plus", "vulnerability_pct", "hcp_missing",
        ],
        "road_hcp": ["dist_paved_road_km", "dist_carrossable_road_km"],
        "road_osm": ["dist_osm_paved_km", "dist_osm_carrossable_km"],
        "context": [
            "population_5km", "population_10km", "population_15km",
            "dist_commune_centroid_km", "commune_population",
            "commune_area_km2", "commune_douar_count",
        ],
        "confidence": [
            "confidence_score", "conf_high", "conf_medium", "conf_unlocated",
        ],
        "geolocation": [c for c in df.columns if c.startswith("geo_")],
    }
    rows = []
    for group, cols in feature_groups.items():
        for col in cols:
            if col in df.columns:
                rows.append({"group": group, "feature": col, "dtype": str(df[col].dtype)})
    pd.DataFrame(rows).to_csv(OUTPUT_DIR / "tables" / "feature_dictionary.csv", index=False)

    summary = df.groupby("province_fr").agg(
        douars=("douar_code", "count"),
        population=("population", "sum"),
        median_target_min=(TARGET, "median"),
        p90_target_min=(TARGET, lambda s: s.quantile(0.9)),
        high_confidence=("confidence", lambda s: (s == "high").sum()),
        medium_confidence=("confidence", lambda s: (s == "medium").sum()),
        unlocated=("confidence", lambda s: (s == "unlocated").sum()),
        located=("lat", lambda s: s.notna().sum()),
    ).reset_index()
    summary.to_csv(OUTPUT_DIR / "tables" / "features_summary.csv", index=False, encoding="utf-8-sig")

    print(f"rows: {len(df)}")
    print(f"columns: {len(df.columns)}")
    print(f"target median: {df[TARGET].median():.1f} min; p90: {df[TARGET].quantile(0.9):.1f} min")
    print(summary.to_string(index=False))
    print(f"\nwrote {INTERIM_DIR / 'features_chefchaouen.parquet'}")
    print(f"wrote {OUTPUT_DIR / 'tables' / 'feature_dictionary.csv'}")


if __name__ == "__main__":
    main()
