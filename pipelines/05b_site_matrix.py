#!/usr/bin/env python3
"""Stage 05b — Site x Douar Two-Leg Travel-Time Matrix & Road Edges Export.

Computes the decision-grade candidate-site x douar travel-time matrix using the exact
Stage 05 connected road graph, anisotropic Tobler walking legs, and seasonal penalties.
Also exports the Stage 05 directed road-graph edges to Parquet for downstream reuse.

Inputs
------
data/interim/douars_geolocated.parquet
data/interim/osm/tth_communes.gpkg
data/interim/rasters/{province}_dem_30m.tif
data/interim/facilities_tth.parquet (for validation gate)
data/interim/douars_access_{province}.parquet (for validation gate)
data/interim/candidate_sites_chefchaouen_scored.parquet or data/interim/m2_suitability_sites.csv
data/raw/osm/morocco-latest.osm.pbf (unless --skip-graph-rebuild)

Outputs
-------
data/interim/chefchaouen_road_edges.parquet
data/interim/chefchaouen_site_douar_times.parquet
data/interim/chefchaouen_site_douar_times_metadata.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Avoid Windows PostGIS PROJ_LIB conflict before geo imports
os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, load_parameters
from rifaccess.geo import metric_crs


def load_stage05():
    """Import pipelines/05_access.py as a module so routing logic is identical."""
    spec = importlib.util.spec_from_file_location("access05", ROOT / "pipelines" / "05_access.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not locate pipelines/05_access.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_sites_gdf(sites_path: Path, m_crs: str) -> gpd.GeoDataFrame:
    """Load candidate sites (.parquet or .csv) and project to metric CRS."""
    if not sites_path.exists():
        raise FileNotFoundError(f"Candidate sites file not found: {sites_path}")
    if sites_path.suffix.lower() == ".parquet":
        df = pd.read_parquet(sites_path)
    else:
        df = pd.read_csv(sites_path, dtype={"site_id": str})

    required = {"site_id", "lon", "lat"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Sites file {sites_path} missing required columns: {sorted(missing)}")

    df = df.copy()
    df["site_id"] = df["site_id"].astype(str)
    gdf = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df["lon"].astype(float), df["lat"].astype(float)),
        crs="EPSG:4326",
    )
    return gdf.to_crs(m_crs).reset_index(drop=True)


def load_graphs_from_edges(gw_df: pd.DataFrame, edges_df: pd.DataFrame) -> dict[str, csr_matrix]:
    """Reconstruct seasonal sparse graphs from saved edges using csr_matrix((w, (u, v)))."""
    n_nodes = len(gw_df)
    u = edges_df["u"].to_numpy(dtype=np.int32)
    v = edges_df["v"].to_numpy(dtype=np.int32)
    return {
        "summer": csr_matrix((edges_df["time_summer_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
        "winter_moderate": csr_matrix((edges_df["time_winter_moderate_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
        "winter_severe": csr_matrix((edges_df["time_winter_severe_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
        "length_m": csr_matrix((edges_df["length_m"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
    }


def compute_site_douar_matrix(
    access05,
    douars_m: gpd.GeoDataFrame,
    targets_m: gpd.GeoDataFrame,
    gw_df: pd.DataFrame,
    graphs: dict[str, csr_matrix],
    dem_arr: np.ndarray,
    dem_transform,
    params: dict,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute (n_douars, n_targets) two-leg travel-time matrices for summer and winter_moderate."""
    k_gw = int(params["access"]["gateways_k"])
    gw_coords = gw_df[["x_m", "y_m"]].to_numpy()
    gw_tree_all = cKDTree(gw_coords)

    # Snap each target (candidate site or health centre) to nearest gateway + walk penalty
    target_coords = np.column_stack([targets_m.geometry.x.to_numpy(), targets_m.geometry.y.to_numpy()])
    target_dists, target_gw_idx = gw_tree_all.query(target_coords, k=1)
    target_snap_sum = (target_dists / 1000.0) / 4.5 * 60.0

    # Douar k-nearest carrossable gateways
    douar_coords = np.column_stack([douars_m.geometry.x.to_numpy(), douars_m.geometry.y.to_numpy()])
    _, g_carr_all = gw_tree_all.query(douar_coords, k=k_gw)

    unique_douar_gws = np.unique(g_carr_all.ravel())
    gw_to_douar_col = np.full(len(gw_coords), -1, dtype=np.int32)
    gw_to_douar_col[unique_douar_gws] = np.arange(len(unique_douar_gws), dtype=np.int32)

    unique_target_gws = np.unique(target_gw_idx)
    gw_to_src_pos = {int(g): idx for idx, g in enumerate(unique_target_gws)}
    target_src_rows = np.array([gw_to_src_pos[int(g)] for g in target_gw_idx], dtype=np.int32)

    # Batched Dijkstra over unique target gateways -> sliced to unique douar gateways
    drive_sub: dict[str, np.ndarray] = {}
    batch_size = 40
    for season in ("summer", "winter_moderate"):
        sub_mat = np.empty((len(unique_target_gws), len(unique_douar_gws)), dtype=np.float32)
        for start in range(0, len(unique_target_gws), batch_size):
            end = min(start + batch_size, len(unique_target_gws))
            batch_srcs = unique_target_gws[start:end]
            d_batch = dijkstra(graphs[season], directed=False, indices=batch_srcs)
            sub_mat[start:end, :] = d_batch[:, unique_douar_gws].astype(np.float32)
        drive_sub[season] = sub_mat

    n_douars = len(douars_m)
    n_targets = len(targets_m)
    t_summer = np.full((n_douars, n_targets), np.inf, dtype=np.float64)
    t_winter_mod = np.full((n_douars, n_targets), np.inf, dtype=np.float64)

    for i in range(n_douars):
        dx, dy = float(douar_coords[i, 0]), float(douar_coords[i, 1])
        g_carr = g_carr_all[i]
        g_carr_cols = gw_to_douar_col[g_carr]

        walk_sum = np.zeros(k_gw, dtype=np.float64)
        walk_wm = np.zeros(k_gw, dtype=np.float64)
        for j, gid in enumerate(g_carr):
            gx, gy = gw_coords[gid]
            ws, wm, _ = access05.anisotropic_walk_minutes(dx, dy, gx, gy, dem_arr, dem_transform)
            walk_sum[j] = ws
            walk_wm[j] = wm

        # Direct walking fallback for very close targets (< 3,000 m straight-line)
        d_to_target = np.hypot(target_coords[:, 0] - dx, target_coords[:, 1] - dy)
        close_idx = np.where(d_to_target < 3000.0)[0]
        direct_sum = np.full(n_targets, np.inf, dtype=np.float64)
        direct_wm = np.full(n_targets, np.inf, dtype=np.float64)
        for t_idx in close_idx:
            tx, ty = target_coords[t_idx]
            ws, wm, _ = access05.anisotropic_walk_minutes(dx, dy, tx, ty, dem_arr, dem_transform)
            direct_sum[t_idx] = ws
            direct_wm[t_idx] = wm

        # Two-leg: min_k(drive[target_gw, douar_gw_k] + snap*mult + walk_k)
        d_slice_sum = drive_sub["summer"][target_src_rows][:, g_carr_cols] + target_snap_sum[:, None] * 1.0
        best_two_sum = (d_slice_sum + walk_sum[None, :]).min(axis=1)
        tot_sum = np.minimum(best_two_sum, direct_sum)

        d_slice_wm = drive_sub["winter_moderate"][target_src_rows][:, g_carr_cols] + target_snap_sum[:, None] * 1.5
        best_two_wm = (d_slice_wm + walk_wm[None, :]).min(axis=1)
        tot_wm = np.minimum(best_two_wm, direct_wm)

        # Monotonicity guard
        tot_wm = np.maximum(tot_wm, tot_sum)

        t_summer[i, :] = tot_sum
        t_winter_mod[i, :] = tot_wm

    return t_summer, t_winter_mod


def run_validation_gate(
    access05,
    province_name: str,
    slug: str,
    road_bbox: tuple[float, float, float, float],
    douars_m: gpd.GeoDataFrame,
    gw_df: pd.DataFrame,
    graphs: dict[str, csr_matrix],
    dem_arr: np.ndarray,
    dem_transform,
    params: dict,
) -> dict:
    """Validate matrix engine against Stage 05 health_centre access times."""
    m_crs = metric_crs()
    fac_gdf = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac_gdf = fac_gdf[fac_gdf.geometry.notna()].copy()
    fac_in_bbox = fac_gdf.cx[road_bbox[0]:road_bbox[2], road_bbox[1]:road_bbox[3]].copy()
    hc_m = fac_in_bbox[fac_in_bbox["type"] == "health_centre"].to_crs(m_crs).copy().reset_index(drop=True)

    t_hc_sum, t_hc_wm = compute_site_douar_matrix(
        access05, douars_m, hc_m, gw_df, graphs, dem_arr, dem_transform, params
    )
    pred_sum = t_hc_sum.min(axis=1)
    pred_wm = t_hc_wm.min(axis=1)

    ref_df = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    ref_df["douar_code"] = ref_df["douar_code"].astype(str)
    comp = pd.DataFrame(
        {
            "douar_code": douars_m["douar_code"].astype(str),
            "pred_sum": pred_sum,
            "pred_wm": pred_wm,
        }
    ).merge(
        ref_df[["douar_code", "time_health_centre_summer_min", "time_health_centre_winter_moderate_min"]],
        on="douar_code",
        how="inner",
    )
    if len(comp) != len(douars_m):
        raise AssertionError(f"Validation merge count mismatch: {len(comp)} vs {len(douars_m)}")

    diff_sum = np.abs(comp["pred_sum"] - comp["time_health_centre_summer_min"])
    diff_wm = np.abs(comp["pred_wm"] - comp["time_health_centre_winter_moderate_min"])

    stats = {
        "health_centres_tested": int(len(hc_m)),
        "douars_matched": int(len(comp)),
        "summer_median_abs_diff_min": round(float(diff_sum.median()), 5),
        "summer_max_abs_diff_min": round(float(diff_sum.max()), 5),
        "winter_mod_median_abs_diff_min": round(float(diff_wm.median()), 5),
        "winter_mod_max_abs_diff_min": round(float(diff_wm.max()), 5),
    }
    print("Validation Gate Stats:", json.dumps(stats, indent=2))

    if stats["summer_median_abs_diff_min"] >= 0.05 or stats["summer_max_abs_diff_min"] >= 1.0:
        raise AssertionError(f"Validation gate failed for summer health_centre: {stats}")
    if stats["winter_mod_median_abs_diff_min"] >= 0.05 or stats["winter_mod_max_abs_diff_min"] >= 1.0:
        raise AssertionError(f"Validation gate failed for winter_moderate health_centre: {stats}")
    return stats


def main() -> None:
    t_start = time.time()
    parser = argparse.ArgumentParser(description="Stage 05b — Site x Douar Travel-Time Matrix & Edges Export.")
    parser.add_argument("--province", required=True, help="Target province (e.g. Chefchaouen, Al Hoceima)")
    parser.add_argument("--sites", default=None, help="Path to candidate sites parquet/csv")
    parser.add_argument(
        "--skip-graph-rebuild",
        action="store_true",
        help="Rebuild sparse graphs from saved road_edges.parquet instead of OSM PBF",
    )
    args = parser.parse_args()

    province_name = args.province
    slug = province_name.lower().replace(" ", "_").replace("'", "")
    params = load_parameters()
    m_crs = metric_crs()
    rasters_dir = INTERIM_DIR / "rasters"

    if args.sites is not None:
        sites_path = Path(args.sites)
    else:
        cand_pq = INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet"
        sites_path = cand_pq if cand_pq.exists() else (INTERIM_DIR / "m2_suitability_sites.csv")

    access05 = load_stage05()
    communes_gdf = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    douars_gdf = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")

    dem_path = rasters_dir / f"{slug}_dem_30m.tif"
    with rasterio.open(dem_path) as src:
        dem_arr = src.read(1)
        dem_arr = np.where(dem_arr == src.nodata, np.nan, dem_arr)
        dem_transform = src.transform

    prov_bounds = communes_gdf[communes_gdf["province"] == province_name].total_bounds
    road_bbox = (
        float(prov_bounds[0] - 0.30),
        float(prov_bounds[1] - 0.25),
        float(prov_bounds[2] + 0.30),
        float(prov_bounds[3] + 0.25),
    )

    gw_path = INTERIM_DIR / f"{slug}_gateways.parquet"
    edges_path = INTERIM_DIR / f"{slug}_road_edges.parquet"

    if args.skip_graph_rebuild:
        print(f"Skipping OSM rebuild: loading {gw_path.name} and {edges_path.name}...")
        gw_df = pd.read_parquet(gw_path)
        edges_df = pd.read_parquet(edges_path)
        graphs = load_graphs_from_edges(gw_df, edges_df)
        gateway_check = {"mode": "skip_graph_rebuild", "gateways": int(len(gw_df)), "edges": int(len(edges_df))}
    else:
        prev_gw = pd.read_parquet(gw_path) if gw_path.exists() else None
        gw_df, graphs = access05.build_road_graph_and_gateways(road_bbox, dem_arr, dem_transform, slug=slug)
        if prev_gw is not None:
            if len(gw_df) != len(prev_gw):
                raise AssertionError(f"Rebuilt gateway count {len(gw_df)} != existing {len(prev_gw)}")
            if not (
                np.allclose(gw_df["x_m"].to_numpy(), prev_gw["x_m"].to_numpy())
                and np.allclose(gw_df["y_m"].to_numpy(), prev_gw["y_m"].to_numpy())
            ):
                raise AssertionError("Rebuilt gateway coordinates do not match existing gateways!")
            print(f"Gateway consistency check PASS: {len(gw_df):,} gateways match existing file exactly.")
            gateway_check = {"status": "PASS", "gateways": int(len(gw_df))}
        else:
            gateway_check = {"status": "NEW", "gateways": int(len(gw_df))}

    all_prov = douars_gdf[douars_gdf["province_fr"] == province_name].copy()
    douars_m = all_prov[all_prov.geometry.notna()].to_crs(m_crs).copy().reset_index(drop=True)
    douars_m["douar_code"] = douars_m["douar_code"].astype(str)
    n_unlocated = int(all_prov.geometry.isna().sum())
    sites_m = load_sites_gdf(sites_path, m_crs)
    print(f"Loaded {len(sites_m)} candidate sites from {sites_path} and {len(douars_m)} located douars ({n_unlocated} unlocated excluded).")

    # Validation gate against Stage 05 health_centre times
    val_stats = run_validation_gate(
        access05, province_name, slug, road_bbox, douars_m, gw_df, graphs, dem_arr, dem_transform, params
    )

    # Compute full site x douar travel-time matrix
    t_mat_sum, t_mat_wm = compute_site_douar_matrix(
        access05, douars_m, sites_m, gw_df, graphs, dem_arr, dem_transform, params
    )

    n_douars = len(douars_m)
    n_sites = len(sites_m)
    site_ids = np.repeat(sites_m["site_id"].to_numpy(dtype=str), n_douars)
    douar_codes = np.tile(douars_m["douar_code"].to_numpy(dtype=str), n_sites)
    # Transpose (n_douars, n_sites) -> (n_sites, n_douars) so rows align with (site_id, douar_code)
    wm_flat = np.round(t_mat_wm.T.ravel(), 2).astype(np.float64)
    sum_flat = np.round(t_mat_sum.T.ravel(), 2).astype(np.float64)
    wm_flat = np.maximum(wm_flat, sum_flat)

    mat_df = pd.DataFrame(
        {
            "site_id": site_ids,
            "douar_code": douar_codes,
            "time_winter_min": wm_flat,
            "time_summer_min": sum_flat,
        }
    )

    # Strict output assertions
    if not np.isfinite(mat_df["time_winter_min"]).all() or not np.isfinite(mat_df["time_summer_min"]).all():
        raise AssertionError("Matrix contains NaN or Inf values!")
    if (mat_df["time_summer_min"] < 0).any() or (mat_df["time_winter_min"] >= 1440).any():
        raise AssertionError("Matrix travel times out of [0, 1440) range!")
    if not (mat_df["time_winter_min"] >= mat_df["time_summer_min"]).all():
        raise AssertionError("Monotonicity violated in final matrix!")
    if mat_df.duplicated(subset=["site_id", "douar_code"]).any():
        raise AssertionError("Duplicate (site_id, douar_code) pairs detected!")

    out_pq = INTERIM_DIR / f"{slug}_site_douar_times.parquet"
    mat_df.to_parquet(out_pq, index=False)

    min_per_douar_wm = mat_df.groupby("douar_code")["time_winter_min"].min()
    metadata = {
        "stage": "05b_site_matrix",
        "label": "decision-grade (Stage 05 network)",
        "province": province_name,
        "sites_source": str(sites_path),
        "method": "two-leg anisotropic Tobler walk (tortuosity=1.25, k=8 nearest gateways) + contracted OSM road Dijkstra + <3km direct walk fallback",
        "season_factors": {
            "summer": {"walk_mult": 1.0, "paved_road_mult": 1.0, "unpaved_road_mult": 1.0},
            "winter_moderate": {
                "walk_mult": 1.5,
                "walk_snow_gt_1200m_mult": 1.30,
                "paved_road_mult": 1.15,
                "unpaved_road_mult": 1.65,
                "road_snow_gt_1200m_mult": 1.25,
            },
        },
        "n_sites": int(n_sites),
        "n_douars": int(n_douars),
        "n_unlocated_douars_excluded": n_unlocated,
        "rows": int(len(mat_df)),
        "gateway_check": gateway_check,
        "validation_gate": val_stats,
        "summary": {
            "matrix_median_winter_min": round(float(mat_df["time_winter_min"].median()), 2),
            "matrix_p90_winter_min": round(float(mat_df["time_winter_min"].quantile(0.90)), 2),
            "per_douar_min_winter_median_min": round(float(min_per_douar_wm.median()), 2),
            "per_douar_min_winter_max_min": round(float(min_per_douar_wm.max()), 2),
        },
        "elapsed_s": round(time.time() - t_start, 1),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_path = INTERIM_DIR / f"{slug}_site_douar_times_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print(f"Wrote {out_pq} ({len(mat_df):,} rows) and {meta_path} in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
