#!/usr/bin/env python3
"""Stage 04 — Terrain Slope & Seasonal Cost Surface (Pilot: Chefchaouen).

Mosaics Copernicus GLO-30 DEM tiles, reprojects to metric CRS (EPSG:32630, 30 m),
clips to the target province + buffer, computes slope (rise/run), and builds
walking friction rasters (seconds per meter) using Tobler's hiking function
across summer, winter_moderate, and winter_severe scenarios.

Also samples terrain attributes (elevation, slope) at each geolocated douar
and writes a verification visualization + JSON metadata.

Inputs
------
data/raw/dem/Copernicus_DSM_COG_10_*_DEM.tif
data/interim/osm/tth_communes.gpkg
data/interim/douars_geolocated.parquet
config/parameters.yml

Outputs
-------
data/interim/rasters/{province}_dem_30m.tif
data/interim/rasters/{province}_slope.tif
data/interim/rasters/{province}_cost_summer.tif
data/interim/rasters/{province}_cost_winter_moderate.tif
data/interim/rasters/{province}_cost_winter_severe.tif
data/interim/rasters/{province}_cost_metadata.json
data/interim/douars_{province}_terrain.csv
output/maps/pilot_{province}_cost_surface.png
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Avoid system-wide PostGIS PROJ_LIB version mismatches on Windows
os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask
from rasterio.merge import merge
from rasterio.warp import Resampling, calculate_default_transform, reproject

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR, load_parameters
from rifaccess.geo import metric_crs


def mosaic_and_reproject_dem(
    province_gdf_4326: gpd.GeoDataFrame,
    out_dem_path: Path,
    resolution_m: float = 30.0,
) -> tuple[np.ndarray, dict]:
    """Mosaic raw DEM tiles, clip to buffered province bbox, and reproject to EPSG:32630."""
    dem_files = sorted((RAW_DIR / "dem").glob("*.tif"))
    if not dem_files:
        raise FileNotFoundError(
            "No DEM tiles found in data/raw/dem/. Run: python scripts/download_data.py --only dem_tiles"
        )

    # Buffer province by ~5 km in metric CRS, then back to 4326 for clean edge coverage
    dst_crs = metric_crs()
    prov_metric = province_gdf_4326.to_crs(dst_crs)
    prov_buffered_metric = prov_metric.buffer(5000).union_all()
    prov_buffered_4326 = gpd.GeoSeries([prov_buffered_metric], crs=dst_crs).to_crs("EPSG:4326")

    bounds_4326 = prov_buffered_4326.total_bounds  # minx, miny, maxx, maxy

    # Select only tiles intersecting the buffered bounds
    datasets = []
    for f in dem_files:
        src = rasterio.open(f)
        b = src.bounds
        intersects = not (
            b.right < bounds_4326[0]
            or b.left > bounds_4326[2]
            or b.top < bounds_4326[1]
            or b.bottom > bounds_4326[3]
        )
        if intersects:
            datasets.append(src)
        else:
            src.close()

    if not datasets:
        raise RuntimeError(f"No DEM tiles intersect bounds {bounds_4326}")

    print(f"Merging {len(datasets)} Copernicus DEM tiles...")
    mosaic_arr, mosaic_transform = merge(datasets, bounds=tuple(bounds_4326))
    mosaic_meta = datasets[0].meta.copy()
    src_crs = datasets[0].crs
    for ds in datasets:
        ds.close()

    # Reproject to metric CRS (EPSG:32630) at exact 30 m resolution
    h, w = mosaic_arr.shape[1], mosaic_arr.shape[2]
    src_bounds = rasterio.transform.array_bounds(h, w, mosaic_transform)
    dst_transform, dst_width, dst_height = calculate_default_transform(
        src_crs, dst_crs, w, h, *src_bounds, resolution=(resolution_m, resolution_m)
    )

    dst_arr = np.full((dst_height, dst_width), np.nan, dtype=np.float32)
    reproject(
        source=mosaic_arr[0].astype(np.float32),
        destination=dst_arr,
        src_transform=mosaic_transform,
        src_crs=src_crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.bilinear,
        src_nodata=mosaic_meta.get("nodata"),
        dst_nodata=np.nan,
    )

    # Mask strictly to buffered province polygon
    out_meta = {
        "driver": "GTiff",
        "height": dst_height,
        "width": dst_width,
        "count": 1,
        "dtype": "float32",
        "crs": dst_crs,
        "transform": dst_transform,
        "nodata": -9999.0,
        "compress": "deflate",
    }

    with rasterio.io.MemoryFile() as memfile:
        with memfile.open(**out_meta) as mem:
            write_arr = np.where(np.isnan(dst_arr), -9999.0, dst_arr)
            mem.write(write_arr, 1)
            clipped, clipped_transform = mask(
                mem, [prov_buffered_metric], crop=True, nodata=-9999.0
            )

    clipped_arr = clipped[0]
    clipped_arr = np.where(clipped_arr == -9999.0, np.nan, clipped_arr)

    final_meta = out_meta.copy()
    final_meta.update({
        "height": clipped_arr.shape[0],
        "width": clipped_arr.shape[1],
        "transform": clipped_transform,
    })

    out_dem_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out_dem_path, "w", **final_meta) as dst:
        dst.write(np.where(np.isnan(clipped_arr), -9999.0, clipped_arr), 1)

    return clipped_arr, final_meta


def compute_slope_and_costs(
    dem_arr: np.ndarray,
    meta: dict,
    params: dict,
    rasters_dir: Path,
    slug: str,
) -> dict[str, np.ndarray]:
    """Compute slope (rise/run) and seasonal walking cost rasters (seconds per meter)."""
    res_x = abs(meta["transform"].a)
    res_y = abs(meta["transform"].e)

    # Gradient in meters per meter (rise/run)
    dz_dy, dz_dx = np.gradient(dem_arr, res_y, res_x)
    slope = np.hypot(dz_dx, dz_dy).astype(np.float32)

    # Write slope raster
    slope_path = rasters_dir / f"{slug}_slope.tif"
    with rasterio.open(slope_path, "w", **meta) as dst:
        dst.write(np.where(np.isnan(slope), -9999.0, slope), 1)

    # Tobler's hiking function: W(S) = 6 * exp(-3.5 * |S + 0.05|) [km/h]
    # Cost in seconds per meter: 3.6 / W(S)
    # Cap slope speed drop at extreme cliffs (S > 1.5 -> ~60 deg) to avoid overflow
    slope_clipped = np.clip(slope, 0.0, 2.0)
    tobler_kmh = 6.0 * np.exp(-3.5 * np.abs(slope_clipped + 0.05))
    base_cost_spm = (3.6 / tobler_kmh).astype(np.float32)

    seasons_cfg = params["seasons"]
    surfaces = {"dem": dem_arr, "slope": slope}

    for season_name, mult in seasons_cfg.items():
        cost = base_cost_spm * float(mult)

        # Apply elevation-based snow penalties for winter scenarios (Architecture Sec 5.4)
        if season_name == "winter_moderate":
            cost = np.where(dem_arr > 1200.0, cost * 1.30, cost)
        elif season_name == "winter_severe":
            cost = np.where(dem_arr > 1500.0, cost * 1.60, cost)
            cost = np.where(dem_arr > 2000.0, cost * 3.00, cost)  # severe snow barrier

        cost = np.where(np.isnan(dem_arr), np.nan, cost).astype(np.float32)
        surfaces[season_name] = cost

        out_path = rasters_dir / f"{slug}_cost_{season_name}.tif"
        with rasterio.open(out_path, "w", **meta) as dst:
            dst.write(np.where(np.isnan(cost), -9999.0, cost), 1)
        print(f"Wrote {out_path}")

    return surfaces


def sample_douar_terrain(
    province_name: str,
    rasters_dir: Path,
    slug: str,
) -> pd.DataFrame:
    """Sample elevation, slope, and baseline walking cost at each douar location."""
    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    prov_douars = douars[douars["province_fr"] == province_name].copy()
    prov_metric = prov_douars.to_crs(metric_crs())
    coords = [(pt.x, pt.y) for pt in prov_metric.geometry]

    def sample_tif(tif_path: Path) -> np.ndarray:
        with rasterio.open(tif_path) as src:
            vals = np.array([v[0] for v in src.sample(coords)], dtype=np.float32)
            return np.where(vals == src.nodata, np.nan, vals)

    prov_douars["elevation_m"] = sample_tif(rasters_dir / f"{slug}_dem_30m.tif")
    prov_douars["slope_rise_run"] = sample_tif(rasters_dir / f"{slug}_slope.tif")
    prov_douars["slope_pct"] = (prov_douars["slope_rise_run"] * 100.0).round(1)
    prov_douars["cost_summer_spm"] = sample_tif(rasters_dir / f"{slug}_cost_summer.tif")
    prov_douars["cost_winter_mod_spm"] = sample_tif(rasters_dir / f"{slug}_cost_winter_moderate.tif")
    prov_douars["cost_winter_sev_spm"] = sample_tif(rasters_dir / f"{slug}_cost_winter_severe.tif")

    # Walking speed (km/h) at douar point in summer
    prov_douars["walk_speed_summer_kmh"] = (3.6 / prov_douars["cost_summer_spm"]).round(2)

    out_csv = INTERIM_DIR / f"douars_{slug}_terrain.csv"
    prov_douars.drop(columns=["geometry"]).to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"Sampled terrain for {len(prov_douars)} douars -> {out_csv}")
    return prov_douars.drop(columns=["geometry"])


def generate_cost_map(
    province_gdf_4326: gpd.GeoDataFrame,
    douars_terrain_df: pd.DataFrame,
    rasters_dir: Path,
    slug: str,
    province_name: str,
) -> None:
    """Create a 2-panel verification map: Elevation/Relief and Winter Walking Cost."""
    maps_dir = OUTPUT_DIR / "maps"
    maps_dir.mkdir(parents=True, exist_ok=True)

    prov_metric = province_gdf_4326.to_crs(metric_crs())
    douars_gdf = gpd.GeoDataFrame(
        douars_terrain_df,
        geometry=gpd.points_from_xy(douars_terrain_df["lon"], douars_terrain_df["lat"]),
        crs="EPSG:4326",
    ).to_crs(metric_crs())

    with rasterio.open(rasters_dir / f"{slug}_dem_30m.tif") as src_dem:
        dem = src_dem.read(1)
        dem = np.where(dem == src_dem.nodata, np.nan, dem)
        extent = [src_dem.bounds.left, src_dem.bounds.right, src_dem.bounds.bottom, src_dem.bounds.top]

    with rasterio.open(rasters_dir / f"{slug}_cost_winter_moderate.tif") as src_cost:
        cost_w = src_cost.read(1)
        cost_w = np.where(cost_w == src_cost.nodata, np.nan, cost_w)
        # Convert to minutes per km for intuitive legend: s/m * 1000 / 60
        min_per_km = cost_w * 1000.0 / 60.0

    fig, axes = plt.subplots(1, 2, figsize=(16, 8))

    # Panel 1: Elevation + Communes
    im1 = axes[0].imshow(dem, extent=extent, cmap="terrain", origin="upper")
    prov_metric.boundary.plot(ax=axes[0], color="#111827", linewidth=0.5, alpha=0.7)
    axes[0].scatter(douars_gdf.geometry.x, douars_gdf.geometry.y, c="#DC2626", s=6, alpha=0.65, label="Douars")
    axes[0].set_title(f"{province_name} — Elevation (Copernicus DEM 30m)", fontsize=13, weight="bold")
    axes[0].set_axis_off()
    cbar1 = fig.colorbar(im1, ax=axes[0], fraction=0.036, pad=0.02)
    cbar1.set_label("Elevation (m)", fontsize=10)

    # Panel 2: Winter Moderate Walking Cost (min/km)
    vmax = np.nanpercentile(min_per_km, 98)
    im2 = axes[1].imshow(min_per_km, extent=extent, cmap="magma_r", vmin=12, vmax=vmax, origin="upper")
    prov_metric.boundary.plot(ax=axes[1], color="white", linewidth=0.5, alpha=0.6)
    axes[1].set_title(f"{province_name} — Winter Moderate Walking Cost (Tobler)", fontsize=13, weight="bold")
    axes[1].set_axis_off()
    cbar2 = fig.colorbar(im2, ax=axes[1], fraction=0.036, pad=0.02)
    cbar2.set_label("Walking effort (minutes per km)", fontsize=10)

    fig.suptitle(
        f"RifAccess Cost Surface — {province_name} Pilot ({len(douars_gdf)} douars)",
        fontsize=16,
        weight="bold",
        y=0.98,
    )
    fig.text(
        0.01,
        0.01,
        "CRS: EPSG:32630 (UTM 30N, 30 m) | Model: Tobler Hiking Function + Winter Elevation Penalties | Source: Copernicus DEM GLO-30",
        fontsize=8,
        color="#4B5563",
    )
    plt.tight_layout()
    out_map = maps_dir / f"pilot_{slug}_cost_surface.png"
    fig.savefig(out_map, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote visualization -> {out_map}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build terrain slope and seasonal cost surface.")
    parser.add_argument("--province", default="Chefchaouen", help="Target province (default: Chefchaouen)")
    args = parser.parse_args()

    province_name = args.province
    slug = province_name.lower().replace(" ", "_").replace("'", "")
    params = load_parameters()

    rasters_dir = INTERIM_DIR / "rasters"
    rasters_dir.mkdir(parents=True, exist_ok=True)

    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    prov_communes = communes[communes["province"] == province_name].copy()
    if prov_communes.empty:
        raise ValueError(f"Province '{province_name}' not found in tth_communes.gpkg")

    dem_path = rasters_dir / f"{slug}_dem_30m.tif"
    print(f"=== Stage 04: Cost Surface for {province_name} ===")
    dem_arr, meta = mosaic_and_reproject_dem(prov_communes, dem_path, resolution_m=float(params["dem"]["resolution_m"]))

    print("Computing slope and seasonal cost surfaces...")
    surfaces = compute_slope_and_costs(dem_arr, meta, params, rasters_dir, slug)

    print("Sampling terrain at douar locations...")
    douar_terrain = sample_douar_terrain(province_name, rasters_dir, slug)

    # Write stage metadata JSON
    metadata = {
        "stage": "04_cost_surface",
        "province": province_name,
        "crs": metric_crs(),
        "resolution_m": params["dem"]["resolution_m"],
        "shape_yx": list(dem_arr.shape),
        "walk_model": params["access"]["walk_model"],
        "seasons": params["seasons"],
        "douars_sampled": int(len(douar_terrain)),
        "stats": {
            "elevation_min_m": float(np.nanmin(dem_arr)),
            "elevation_max_m": float(np.nanmax(dem_arr)),
            "elevation_mean_m": float(np.nanmean(dem_arr)),
            "douar_median_elevation_m": float(douar_terrain["elevation_m"].median()),
            "douar_median_slope_pct": float(douar_terrain["slope_pct"].median()),
            "douar_p90_slope_pct": float(douar_terrain["slope_pct"].quantile(0.9)),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_path = rasters_dir / f"{slug}_cost_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Wrote metadata -> {meta_path}")

    print("Generating verification map...")
    generate_cost_map(prov_communes, douar_terrain, rasters_dir, slug, province_name)
    print("Stage 04 complete!")


if __name__ == "__main__":
    main()
