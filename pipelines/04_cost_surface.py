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

from matplotlib.patches import Patch
from rifaccess.cartography import (
    discrete_cmap_and_norm,
    draw_base_context,
    ensure_crs,
    place_labels_no_overlap,
    render_project_map,
)
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR, load_parameters
from rifaccess.geo import metric_crs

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
    """Sample elevation, slope, and baseline walking cost at each located douar location."""
    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    prov_douars = douars[douars["province_fr"] == province_name].copy()
    loc_mask = prov_douars.geometry.notna()
    prov_metric = prov_douars.loc[loc_mask].to_crs(metric_crs())
    coords = [(pt.x, pt.y) for pt in prov_metric.geometry]

    def sample_tif(tif_path: Path) -> np.ndarray:
        out = np.full(len(prov_douars), np.nan, dtype=np.float32)
        if not coords:
            return out
        with rasterio.open(tif_path) as src:
            vals = np.array([v[0] for v in src.sample(coords)], dtype=np.float32)
            vals = np.where(vals == src.nodata, np.nan, vals)
            out[loc_mask.to_numpy()] = vals
            return out

    prov_douars["elevation_m"] = sample_tif(rasters_dir / f"{slug}_dem_30m.tif")
    prov_douars["slope_rise_run"] = sample_tif(rasters_dir / f"{slug}_slope.tif")
    prov_douars["slope_pct"] = (prov_douars["slope_rise_run"] * 100.0).round(1)
    prov_douars["cost_summer_spm"] = sample_tif(rasters_dir / f"{slug}_cost_summer.tif")
    prov_douars["cost_winter_mod_spm"] = sample_tif(rasters_dir / f"{slug}_cost_winter_moderate.tif")
    prov_douars["cost_winter_sev_spm"] = sample_tif(rasters_dir / f"{slug}_cost_winter_severe.tif")

    # Walking speed (km/h) at douar point in summer (NaN for unlocated douars)
    prov_douars["walk_speed_summer_kmh"] = np.where(
        prov_douars["cost_summer_spm"] > 0,
        np.round(3.6 / prov_douars["cost_summer_spm"], 2),
        np.nan,
    )

    out_csv = INTERIM_DIR / f"douars_{slug}_terrain.csv"
    prov_douars.drop(columns=["geometry"]).to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"Sampled terrain for {int(loc_mask.sum())}/{len(prov_douars)} located douars -> {out_csv}")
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
    for legacy in (maps_dir / f"pilot_{slug}_cost_surface.png", maps_dir / f"pilot_{slug}_cost_surface.svg"):
        if legacy.exists():
            legacy.unlink()

    loc_df = douars_terrain_df[douars_terrain_df["lat"].notna() & douars_terrain_df["lon"].notna()].copy()
    douars_m = ensure_crs(
        gpd.GeoDataFrame(
            loc_df,
            geometry=gpd.points_from_xy(loc_df["lon"], loc_df["lat"]),
            crs="EPSG:4326",
        )
    )

    with rasterio.open(rasters_dir / f"{slug}_dem_30m.tif") as src_dem:
        dem = src_dem.read(1)
        dem = np.where(dem == src_dem.nodata, np.nan, dem)
        extent = [src_dem.bounds.left, src_dem.bounds.right, src_dem.bounds.bottom, src_dem.bounds.top]

    with rasterio.open(rasters_dir / f"{slug}_cost_winter_moderate.tif") as src_cost:
        cost_w = src_cost.read(1)
        cost_w = np.where(cost_w == src_cost.nodata, np.nan, cost_w)
        min_per_km = cost_w * 1000.0 / 60.0

    dem_bins = [0.0, 250.0, 500.0, 900.0, 1200.0, 1600.0, 2300.0]
    dem_cmap, dem_norm = discrete_cmap_and_norm("cividis", dem_bins)
    dem_labels = ["0 – 250 m", "250 – 500 m", "500 – 900 m", "900 – 1 200 m (seuil neige)", "1 200 – 1 600 m", "> 1 600 m"]

    cost_bins = [10.0, 15.0, 22.0, 30.0, 45.0, 60.0, 120.0]
    cost_cmap, cost_norm = discrete_cmap_and_norm("viridis", cost_bins)
    cost_labels = ["10 – 15 min/km", "15 – 22 min/km", "22 – 30 min/km", "30 – 45 min/km", "45 – 60 min/km", "> 60 min/km"]

    def draw_dem_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
        ax.imshow(dem, extent=extent, cmap=dem_cmap, norm=dem_norm, alpha=0.72, origin="upper", zorder=1.5)
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        ax.scatter(douars_m.geometry.x, douars_m.geometry.y, c="#D55E00", s=7, alpha=0.80, edgecolors="white", linewidths=0.25, zorder=6)
        place_labels_no_overlap(ax, communes_m, "commune_name_fr", fontsize=7.0, bold=False, min_dist_m=12500.0)
        handles = [Patch(facecolor=dem_cmap(i), edgecolor="#4B5563", linewidth=0.4, label=dem_labels[i]) for i in range(len(dem_labels))]
        ax.legend(handles=handles, title="Altitude (m)", title_fontsize=9.0, fontsize=8.0, loc="lower left", frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.92)

    def draw_cost_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
        ax.imshow(min_per_km, extent=extent, cmap=cost_cmap, norm=cost_norm, alpha=0.78, origin="upper", zorder=1.5)
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        place_labels_no_overlap(ax, communes_m, "commune_name_fr", fontsize=7.0, bold=False, min_dist_m=12500.0)
        handles = [Patch(facecolor=cost_cmap(i), edgecolor="#4B5563", linewidth=0.4, label=cost_labels[i]) for i in range(len(cost_labels))]
        ax.legend(handles=handles, title="Effort de marche (min/km)", title_fontsize=9.0, fontsize=8.0, loc="lower left", frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.92)

    render_project_map(
        communes_gdf=province_gdf_4326,
        title=f"Le relief du Rif multiplie par 3 à 4 l'effort de marche hivernal à {province_name}",
        subtitle=f"Altitude (MNT 30 m) et coût de marche Tobler en hiver modéré ({len(douars_m)}/{len(douars_terrain_df)} douars localisés)",
        sources_text="Copernicus DEM GLO-30 ; HCP RGPH 2024 ; OpenStreetMap",
        out_stem=maps_dir / f"pilot_{slug}_cost_surface",
        panel_draw_fns=[draw_dem_panel, draw_cost_panel],
        panel_titles=["Altitude et localisation des douars (m)", "Effort de marche — Hiver modéré (min/km)"],
        dem_metric_path=rasters_dir / f"{slug}_dem_30m.tif",
        figsize=(16.0, 8.5),
    )
    print(f"Wrote visualization -> {maps_dir / f'pilot_{slug}_cost_surface.png'} & .svg")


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
