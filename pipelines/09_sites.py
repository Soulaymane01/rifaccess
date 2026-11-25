#!/usr/bin/env python3
"""Stage 09 — candidate sites for M2 (Chefchaouen pilot).

Generates a 1 km grid inside Chefchaouen, filters by terrain and road access,
and attaches population context, existing facility proximity, and commune.

The output is the input to the M2 suitability model and the placement optimizer.
It does **not** yet contain a site×douar travel-time matrix; that is a separate
dependency on the Stage 05 graph.

Outputs
-------
data/interim/candidate_sites_chefchaouen.parquet
data/interim/candidate_sites_chefchaouen.csv
output/maps/m2_candidate_sites.png
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR, load_parameters  # noqa: E402

METRIC = "EPSG:32630"
DRIVABLE = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
    "residential", "living_street", "service", "track", "road",
}
PAVED = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
    "residential",
}
UNPAVED_RE = re.compile(r"surface\"=>\"(?:unpaved|dirt|earth|ground|gravel|mud|sand|grass)", re.I)


def sample_raster(arr: np.ndarray, transform, x: np.ndarray, y: np.ndarray, nodata=None):
    inv = ~transform
    cols, rows = inv * (x, y)
    r = np.rint(rows).astype(int)
    c = np.rint(cols).astype(int)
    h, w = arr.shape
    valid = (r >= 0) & (r < h) & (c >= 0) & (c < w)
    out = np.full(len(x), np.nan, dtype=float)
    if valid.any():
        vals = arr[r[valid], c[valid]].astype(float)
        if nodata is not None:
            vals[vals == nodata] = np.nan
        out[valid] = vals
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    ap.add_argument("--grid-m", type=int, default=1000)
    ap.add_argument("--max-slope-pct", type=float, default=15.0)
    ap.add_argument("--max-road-m", type=float, default=2000.0)
    ap.add_argument("--min-pop-5km", type=float, default=1000.0)
    args = ap.parse_args()
    province = args.province
    slug = province.lower().replace(" ", "_")

    OUT = OUTPUT_DIR / "maps"
    OUT.mkdir(parents=True, exist_ok=True)

    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    communes["commune_code"] = communes["commune_code"].astype(str)
    prov = communes[communes["province"].astype(str) == province].copy()
    if prov.empty:
        raise ValueError(f"Province {province!r} not found")
    prov_m = prov.to_crs(METRIC)
    prov_geom = prov_m.geometry.union_all()

    dem_path = INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif"
    slope_path = INTERIM_DIR / "rasters" / f"{slug}_slope.tif"
    with rasterio.open(dem_path) as src:
        dem = src.read(1).astype(float)
        dem[dem == src.nodata] = np.nan
        transform = src.transform
        shape = dem.shape
        crs = src.crs
    with rasterio.open(slope_path) as src:
        slope = src.read(1).astype(float)
        slope[slope == src.nodata] = np.nan

    # OSM roads inside the province bbox
    pbf = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    bounds_4326 = prov.to_crs("EPSG:4326").total_bounds
    roads = gpd.read_file(pbf, layer="lines", bbox=tuple(bounds_4326), where="highway IS NOT NULL")
    roads = roads[roads["highway"].isin(DRIVABLE)].to_crs(METRIC).explode(index_parts=False)
    if "other_tags" in roads.columns:
        unpaved = roads["other_tags"].fillna("").astype(str).str.contains(UNPAVED_RE)
        roads["is_paved"] = roads["highway"].isin(PAVED) & ~unpaved
    else:
        roads["is_paved"] = roads["highway"].isin(PAVED)
    print(f"roads: {len(roads):,} segments, {roads['is_paved'].mean()*100:.1f}% paved")

    # Rasterize roads and compute distance (metres, 30 m pixels)
    def road_distance(gdf) -> np.ndarray:
        if gdf.empty:
            return np.full(shape, np.inf)
        mask = rasterize(
            ((geom, 1) for geom in gdf.geometry if geom is not None),
            out_shape=shape, transform=transform, fill=0, all_touched=True, dtype="uint8",
        )
        return distance_transform_edt(mask == 0, sampling=30.0)

    dist_road = road_distance(roads)
    dist_paved = road_distance(roads[roads["is_paved"]])

    # Candidate grid
    minx, miny, maxx, maxy = prov_m.total_bounds
    xs = np.arange(minx + args.grid_m / 2, maxx, args.grid_m)
    ys = np.arange(miny + args.grid_m / 2, maxy, args.grid_m)
    xx, yy = np.meshgrid(xs, ys)
    x = xx.ravel(); y = yy.ravel()
    pts = gpd.GeoSeries([Point(a, b) for a, b in zip(x, y)], crs=METRIC)
    inside = pts.within(prov_geom)
    x = x[inside.to_numpy()]; y = y[inside.to_numpy()]
    print(f"grid points inside province: {len(x):,}")

    # Sample terrain and road distance
    elev = sample_raster(dem, transform, x, y)
    slope_pct = sample_raster(slope, transform, x, y) * 100.0
    road_m = sample_raster(dist_road, transform, x, y)
    paved_m = sample_raster(dist_paved, transform, x, y)

    # Population context from the geolocated douars
    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    douars = douars[douars["province_fr"] == province].to_crs(METRIC)
    dcoords = np.column_stack([douars.geometry.x, douars.geometry.y])
    dtree = cKDTree(dcoords)
    dpop = douars["population"].to_numpy(dtype=float)
    pop = {}
    for radius in (5, 10, 15):
        idx = dtree.query_ball_point(np.column_stack([x, y]), r=radius * 1000)
        pop[radius] = np.array([dpop[np.asarray(ii, dtype=int)].sum() for ii in idx], dtype=float)
    dist_douar, _ = dtree.query(np.column_stack([x, y]), k=1)
    dist_douar = dist_douar / 1000.0

    # Existing health centres (bundle handoff = official inventory)
    facilities = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    hc = facilities[
        (facilities["type"] == "health_centre")
        & facilities["province"].astype(str).str.contains(province, case=False, na=False)
    ].to_crs(METRIC)
    hcoords = np.column_stack([hc.geometry.x, hc.geometry.y])
    htree = cKDTree(hcoords)
    dist_hc, _ = htree.query(np.column_stack([x, y]), k=1)
    dist_hc = dist_hc / 1000.0

    # Commune assignment and centroid distance
    cand = gpd.GeoDataFrame(
        {
            "x_m": x, "y_m": y, "elevation_m": elev, "slope_pct": slope_pct,
            "dist_road_m": road_m, "dist_paved_road_m": paved_m,
            "pop_5km": pop[5], "pop_10km": pop[10], "pop_15km": pop[15],
            "dist_nearest_douar_km": dist_douar, "dist_nearest_health_km": dist_hc,
        },
        geometry=gpd.points_from_xy(x, y), crs=METRIC,
    )
    cand = gpd.sjoin(cand, prov_m[["commune_code", "commune_name_fr", "province", "geometry"]],
                     how="left", predicate="within").drop(columns=["index_right"], errors="ignore")
    cent = prov_m.geometry.representative_point()
    cdf = pd.DataFrame({"commune_code": prov_m["commune_code"].to_numpy(),
                        "cx": cent.x.to_numpy(), "cy": cent.y.to_numpy()})
    cmap = dict(zip(cdf["commune_code"], zip(cdf["cx"], cdf["cy"])))
    cx = cand["commune_code"].map(lambda c: cmap.get(c, (np.nan, np.nan))[0]).to_numpy()
    cy = cand["commune_code"].map(lambda c: cmap.get(c, (np.nan, np.nan))[1]).to_numpy()
    cand["dist_commune_centroid_km"] = np.hypot(cand["x_m"] - cx, cand["y_m"] - cy) / 1000.0
    cand["near_existing_health"] = (cand["dist_nearest_health_km"] < 1.0).astype(int)
    cand["lon"] = cand.to_crs("EPSG:4326").geometry.x
    cand["lat"] = cand.to_crs("EPSG:4326").geometry.y

    # Feasibility filter
    before = len(cand)
    cand = cand[
        (cand["slope_pct"] <= args.max_slope_pct)
        & (cand["dist_road_m"] <= args.max_road_m)
        & (cand["pop_5km"] >= args.min_pop_5km)
        & cand["commune_code"].notna()
    ].copy()
    cand = cand.sort_values(["commune_code", "pop_5km"], ascending=[True, False]).reset_index(drop=True)
    cand["site_id"] = [f"M2-{i:04d}" for i in range(1, len(cand) + 1)]

    # Stage 05c constraints: flags, not automatic exclusions. The policy below
    # excludes protected areas and the 100-year JRC flood zone by default.
    params = load_parameters()
    policy = params.get("constraints", {})
    constraints_path = INTERIM_DIR / f"candidate_sites_constraints_{slug}.csv"
    constraint_cols = []
    if constraints_path.exists():
        cons = pd.read_csv(constraints_path, dtype={"site_id": str, "commune_code": str})
        cons["site_id"] = cons["site_id"].astype(str)
        cand = cand.merge(cons, on="site_id", how="left", suffixes=("", "_constraint"))
        for col in ("in_protected_area_osm", "in_forest_osm", "near_river_100m", "near_river_200m",
                    "flood_zone_100yr_jrc", "flood_zone_500yr_jrc"):
            if col in cand.columns:
                cand[col] = pd.to_numeric(cand[col], errors="coerce").fillna(0).astype(int)
        exclude_500 = bool(policy.get("exclude_flood_500yr", False))
        cand["eligible_for_r2"] = (
            (cand["in_protected_area_osm"] == 0)
            & (cand["flood_zone_100yr_jrc"] == 0)
            & ((cand["flood_zone_500yr_jrc"] == 0) if exclude_500 else True)
            & ((cand["in_forest_osm"] == 0) if policy.get("exclude_forest", False) else True)
        ).astype(int)
        cand["constraint_status"] = np.select(
            [
                cand["in_protected_area_osm"] == 1,
                cand["flood_zone_100yr_jrc"] == 1,
                exclude_500 & (cand["flood_zone_500yr_jrc"] == 1),
                cand["in_forest_osm"] == 1,
                cand["flood_zone_500yr_jrc"] == 1,
                cand["near_river_100m"] == 1,
            ],
            [
                "excluded_protected_area",
                "excluded_flood_100yr",
                "excluded_flood_500yr",
                "flagged_forest",
                "flagged_flood_500yr",
                "flagged_near_river_100m",
            ],
            default="eligible",
        )
        constraint_cols = [
            "in_protected_area_osm", "protected_area_name_osm", "dist_protected_area_m",
            "in_forest_osm", "forest_type_osm", "dist_forest_m",
            "dist_river_m", "near_river_100m", "near_river_200m",
            "flood_zone_100yr_jrc", "flood_zone_500yr_jrc",
            "constraint_summary", "eligible_for_r2", "constraint_status",
        ]
        print(
            f"constraints: {int((cand['eligible_for_r2'] == 1).sum())} eligible / {len(cand)}; "
            f"protected {int((cand['in_protected_area_osm'] == 1).sum())}, "
            f"flood100 {int((cand['flood_zone_100yr_jrc'] == 1).sum())}, "
            f"forest {int((cand['in_forest_osm'] == 1).sum())}"
        )
    else:
        cand["eligible_for_r2"] = 1
        cand["constraint_status"] = "constraints_not_available"

    keep = [
        "site_id", "commune_code", "commune_name_fr", "province", "lon", "lat",
        "x_m", "y_m", "elevation_m", "slope_pct", "dist_road_m", "dist_paved_road_m",
        "pop_5km", "pop_10km", "pop_15km", "dist_nearest_douar_km",
        "dist_nearest_health_km", "dist_commune_centroid_km", "near_existing_health",
    ] + [c for c in constraint_cols if c in cand.columns]
    cand = cand[keep]
    cand.to_parquet(INTERIM_DIR / f"candidate_sites_{slug}.parquet", index=False)
    cand.to_csv(INTERIM_DIR / f"candidate_sites_{slug}.csv", index=False, encoding="utf-8-sig")
    print(f"candidate sites: {before:,} grid cells -> {len(cand):,} feasible")
    print(cand[["slope_pct", "dist_road_m", "pop_5km", "dist_nearest_health_km"]].describe().round(1).to_string())

    # Map
    fig, ax = plt.subplots(figsize=(12, 10))
    prov.plot(ax=ax, color="#F9FAFB", edgecolor="#9CA3AF", linewidth=0.8)
    cand_gdf = gpd.GeoDataFrame(cand, geometry=gpd.points_from_xy(cand["lon"], cand["lat"]), crs="EPSG:4326")
    cand_gdf.plot(ax=ax, column="pop_5km", cmap="viridis", markersize=14, legend=True,
                  legend_kwds={"label": "Population within 5 km", "shrink": 0.6})
    if len(hc):
        hc.to_crs("EPSG:4326").plot(ax=ax, color="#DC2626", marker="+", markersize=45, label="Existing health centre")
    ax.set_title(f"{province} — candidate sites for M2 ({len(cand):,} feasible)", fontsize=14, weight="bold")
    ax.set_axis_off()
    ax.legend(loc="lower left")
    fig.text(0.01, 0.01, "Filters: slope ≤ 15%, road ≤ 2 km, population within 5 km ≥ 1,000. Constraints from Stage 05c; protected area and 100-year flood excluded in R2.",
             fontsize=8, color="#6B7280")
    plt.tight_layout()
    fig.savefig(OUT / "m2_candidate_sites.png", dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {OUT / 'm2_candidate_sites.png'}")


if __name__ == "__main__":
    main()
