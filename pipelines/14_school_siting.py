#!/usr/bin/env python3
"""Stage 14 — primary-school siting for a province (M2 + R2).

The site x douar matrix from Stage 05b is **tier-agnostic**: it stores site to
douar travel time and does not depend on the service type. School siting can
therefore reuse `chefchaouen_site_douar_times.parquet` directly; no new matrix
is needed.

What differs from health siting:

- demand is the HCP **7–12 population** by commune, allocated to douars by
  under-15 share (the census 7–12 cohort corresponds to ages 6–11);
- schools are the **151 official MENPS primary schools**, with the official
  school-access table for all 792 douars;
- candidate sites within 1 km of an official primary school are excluded;
- protected areas and the JRC 100-year flood are excluded; forest, river
  proximity and the 500-year flood are flags;
- policy threshold is **30 min** (analysis: 15/30/45);
- budget is 2/4/6 M MAD at **2 M MAD per primary school [ASSUMPTION]**;
- equity is **primary-age need ∩ school EARI**;
- balanced is the midpoint of the equity coverage achieved by the efficient and
  equity-first portfolios (a fixed 50% floor is non-binding for schools).

Outputs
-------
data/interim/school_sites_chefchaouen_scored.parquet
output/tables/school_m2_cv.csv
output/tables/school_m2_importance.csv
output/tables/school_sites_scored.csv
output/tables/school_plans.csv
output/tables/school_sites.csv
output/maps/school_siting.png
models/school_site_suitability/{model.txt,features.json,metrics.json,CARD.md}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import geopandas as gpd
import lightgbm as lgb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.cartography import (
    draw_base_context,
    draw_categorical_points,
    ensure_crs,
    render_project_map,
)  # noqa: E402
from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR, RAW_DIR, load_parameters  # noqa: E402
from rifaccess.demographics import allocate_primary_age, load_primary_age_by_commune  # noqa: E402
from rifaccess.index import add_school_eari, attach_official_school_access  # noqa: E402
from rifaccess.optimize import solve_mclp  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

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
FEATURES = [
    "elevation_m", "slope_pct", "dist_road_m", "dist_paved_road_m",
    "pop_5km", "pop_10km", "pop_15km", "dist_nearest_douar_km",
    "dist_commune_centroid_km",
]
FACILITIES = INTERIM_DIR / "facilities_tth.parquet"


def sample_raster(arr: np.ndarray, transform, x: np.ndarray, y: np.ndarray, nodata=None) -> np.ndarray:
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


def make_model() -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(
        n_estimators=350, learning_rate=0.05, num_leaves=15,
        min_child_samples=10, subsample=0.8, colsample_bytree=0.8,
        class_weight="balanced", random_state=42, n_jobs=-1, verbose=-1,
    )


def weighted_pct(mask: np.ndarray, w: np.ndarray) -> float:
    return float(100.0 * w[mask].sum() / w.sum())


def group_pct(mask: np.ndarray, group: np.ndarray, w: np.ndarray) -> float:
    denom = w[group].sum()
    return float(100.0 * w[mask & group].sum() / denom) if denom > 0 else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    ap.add_argument(
        "--confidence", choices=("all", "high"), default="all",
        help="School demand: all douars (primary) or high-confidence only (sensitivity).",
    )
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    matrix_path = INTERIM_DIR / f"{slug}_site_douar_times.parquet"
    official_schools_path = INTERIM_DIR / f"primary_schools_official_{slug}.csv"
    official_access_path = INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"

    for p in (OUTPUT_DIR / "tables", OUTPUT_DIR / "maps", MODELS_DIR / scoped_name("school_site_suitability", slug)):
        p.mkdir(parents=True, exist_ok=True)
    model_dir = MODELS_DIR / scoped_name("school_site_suitability", slug)
    params = load_parameters()
    cost_per_school = float(params.get("costs_mad", {}).get("primary_school", 2_000_000))

    sites = pd.read_parquet(INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet")
    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    if official_access_path.exists():
        access = pd.read_parquet(official_access_path)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        demand = attach_official_school_access(demand, access)
        print(f"official school access: {len(access)} douars")
    else:
        print("WARNING: official school access table missing; using the old Stage 05 school times")

    primary = load_primary_age_by_commune(set(demand["commune_code"]))
    demand = allocate_primary_age(demand, primary)
    n_all = len(demand)
    demand = demand[demand["time_primary_school_winter_moderate_min"].notna()].reset_index(drop=True)
    demand = add_school_eari(demand, params, need_share=demand["primary_age_share"])
    if args.confidence == "high":
        demand = demand[demand["confidence"].astype(str).str.lower() == "high"].copy()
    demand = demand.sort_values("douar_code").reset_index(drop=True)
    children_total = float(demand["primary_age_population"].sum())
    print(
        f"primary-age demand: {children_total:,.0f} children in "
        f"{len(demand)} located douars of {n_all} (HCP 7-12, {len(primary)} communes; "
        f"{n_all - len(demand)} unlocated excluded)"
    )
    if children_total <= 0:
        reason = (
            "HCP 7-12 demand could not be allocated: share_under_15 is missing for "
            "all located douars. No synthetic demand or school plan was created."
        )
        print(f"ERROR: {reason}")
        skip = {
            "province": province,
            "slug": slug,
            "skipped": True,
            "reason": reason,
        }
        (OUTPUT_DIR / "tables" / f"{scoped_name('school_skipped', slug)}.json").write_text(
            json.dumps(skip, indent=2), encoding="utf-8"
        )
        return
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    communes["commune_code"] = communes["commune_code"].astype(str)
    prov = communes[communes["province"].astype(str) == province].copy()
    prov_m = prov.to_crs(METRIC)

    n_off_total = 0
    if official_schools_path.exists():
        off = pd.read_csv(official_schools_path, dtype={"commune_code": str})
        off["commune_code"] = off["commune_code"].astype(str)
        n_off_total = len(off)
        off = off[off["lat"].notna() & off["lon"].notna()].reset_index(drop=True)
        schools = gpd.GeoDataFrame(
            off, geometry=gpd.points_from_xy(off["lon"], off["lat"]), crs="EPSG:4326"
        ).to_crs(METRIC)
        print(f"official primary schools: {len(schools)} located of {n_off_total} ({n_off_total - len(schools)} unlocated)")
    else:
        fac = gpd.read_parquet(FACILITIES)
        ch = fac[fac["province"].astype(str) == province]
        schools = ch[ch["type"] == "primary_school"].to_crs(METRIC).copy()
        print(f"WARNING: official school file missing; using {len(schools)} HOT/OSM schools")
    if schools.empty:
        raise RuntimeError(f"No primary schools found for {province}")

    # Site -> nearest existing primary school
    stree = cKDTree(np.column_stack([schools.geometry.x, schools.geometry.y]))
    dist_school, _ = stree.query(np.column_stack([sites["x_m"], sites["y_m"]]), k=1)
    sites["dist_nearest_primary_school_km"] = dist_school / 1000.0
    sites["near_existing_school"] = (sites["dist_nearest_primary_school_km"] < 1.0).astype(int)
    print(f"candidate sites: {len(sites)}; within 1 km of a school: {int(sites['near_existing_school'].sum())}")

    # ------------------------------------------------------------------
    # School presence model (M2). Same features as health, no school distance.
    # ------------------------------------------------------------------
    with rasterio.open(INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif") as src:
        dem = src.read(1).astype(float)
        dem[dem == src.nodata] = np.nan
        transform, shape = src.transform, dem.shape
    with rasterio.open(INTERIM_DIR / "rasters" / f"{slug}_slope.tif") as src:
        slope = src.read(1).astype(float)
        slope[slope == src.nodata] = np.nan

    bbox = tuple(prov.to_crs("EPSG:4326").total_bounds)
    roads = gpd.read_file(RAW_DIR / "osm" / "morocco-latest.osm.pbf", layer="lines",
                          bbox=bbox, where="highway IS NOT NULL")
    roads = roads[roads["highway"].isin(DRIVABLE)].to_crs(METRIC).explode(index_parts=False)
    if "other_tags" in roads.columns:
        unpaved = roads["other_tags"].fillna("").astype(str).str.contains(UNPAVED_RE)
        roads["is_paved"] = roads["highway"].isin(PAVED) & ~unpaved
    else:
        roads["is_paved"] = roads["highway"].isin(PAVED)

    def road_distance(gdf) -> np.ndarray:
        if gdf.empty:
            return np.full(shape, np.inf)
        mask = rasterize(((g, 1) for g in gdf.geometry if g is not None),
                         out_shape=shape, transform=transform, fill=0,
                         all_touched=True, dtype="uint8")
        return distance_transform_edt(mask == 0, sampling=30.0)

    d_all = road_distance(roads)
    d_paved = road_distance(roads[roads["is_paved"]])

    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    douars = douars[
        (douars["province_fr"] == province) & douars.geometry.notna()
    ].to_crs(METRIC)
    dcoords = np.column_stack([douars.geometry.x, douars.geometry.y])
    dtree = cKDTree(dcoords)
    dpop = douars["population"].to_numpy(dtype=float)
    cent = prov_m.geometry.representative_point()
    cmap = dict(zip(prov_m["commune_code"], zip(cent.x, cent.y)))

    def context(x: np.ndarray, y: np.ndarray) -> dict:
        pts = np.column_stack([x, y])
        out = {}
        for radius in (5, 10, 15):
            idx = dtree.query_ball_point(pts, r=radius * 1000)
            out[f"pop_{radius}km"] = np.array([dpop[np.asarray(ii, dtype=int)].sum() for ii in idx])
        out["dist_nearest_douar_km"] = dtree.query(pts, k=1)[0] / 1000.0
        pts_gdf = gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=METRIC)
        joined = gpd.sjoin(pts_gdf, prov_m[["commune_code", "geometry"]], how="left", predicate="within")
        codes = joined["commune_code"].astype(str).to_numpy()
        cx = np.array([cmap.get(c, (np.nan, np.nan))[0] for c in codes])
        cy = np.array([cmap.get(c, (np.nan, np.nan))[1] for c in codes])
        out["dist_commune_centroid_km"] = np.hypot(x - cx, y - cy) / 1000.0
        out["commune_code"] = codes
        return out

    sx = schools.geometry.x.to_numpy()
    sy = schools.geometry.y.to_numpy()
    pos = pd.DataFrame({
        "site_id": [f"SCH-{i:03d}" for i in range(len(schools))],
        "elevation_m": sample_raster(dem, transform, sx, sy),
        "slope_pct": sample_raster(slope, transform, sx, sy) * 100.0,
        "dist_road_m": sample_raster(d_all, transform, sx, sy),
        "dist_paved_road_m": sample_raster(d_paved, transform, sx, sy),
        "label": 1,
    })
    pos_ctx = context(sx, sy)
    for key, value in pos_ctx.items():
        pos[key] = value

    neg_pool = sites[sites["dist_nearest_primary_school_km"] > 2.0].copy()
    neg = neg_pool.sample(n=min(320, len(neg_pool)), random_state=42).copy()
    neg["label"] = 0

    train = pd.concat([pos[FEATURES + ["label", "commune_code"]],
                       neg[FEATURES + ["label", "commune_code"]]], ignore_index=True)
    train[FEATURES] = train[FEATURES].apply(pd.to_numeric, errors="coerce")
    train = train.dropna(subset=["commune_code"]).reset_index(drop=True)
    print(f"school M2 rows: {len(train)} ({int(train.label.sum())} positives, {int((train.label == 0).sum())} pseudo-absences)")
    train.to_parquet(INTERIM_DIR / f"{scoped_name('m2_school_training', slug)}.parquet", index=False)

    X = train[FEATURES]
    y = train["label"].to_numpy()
    groups = train["commune_code"].to_numpy()
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    oof = np.full(len(train), np.nan)
    for tr, te in sgkf.split(X, y, groups):
        model = make_model()
        model.fit(X.iloc[tr], y[tr])
        oof[te] = model.predict_proba(X.iloc[te])[:, 1]
    auc = float(roc_auc_score(y, oof))
    ap = float(average_precision_score(y, oof))

    final = make_model()
    final.fit(X, y)
    final.booster_.save_model(str(model_dir / "model.txt"))
    sites["school_suitability"] = final.predict_proba(sites[FEATURES])[:, 1]

    try:
        import shap
        expl = shap.TreeExplainer(final)
        sv = expl.shap_values(sites[FEATURES])
        if isinstance(sv, list):
            sv = sv[1]
        sv = np.asarray(sv)
        if sv.ndim == 3:
            sv = sv[:, :, 1]
        importance = np.abs(sv).mean(axis=0)
        method = "mean_abs_shap"
    except Exception as exc:  # noqa: BLE001
        print("SHAP failed:", exc)
        importance = final.feature_importances_.astype(float)
        method = "gain"
    imp = pd.DataFrame({"feature": FEATURES, "importance": importance}).sort_values("importance", ascending=False)
    imp["rank"] = np.arange(1, len(imp) + 1)

    # ------------------------------------------------------------------
    # Demand: HCP 7-12 population, allocated to douars by under-15 share.
    # ------------------------------------------------------------------
    children = demand["primary_age_population"].fillna(0).to_numpy(dtype=float)
    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    if demand["vulnerability_pct"].notna().any():
        vuln = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median()).to_numpy(dtype=float)
    else:
        print(f"WARNING: vulnerability_pct unavailable for {province}; vulnerability weighting disabled")
        vuln = np.zeros(len(demand), dtype=float)
    equity_mask = demand["school_equity_intersection"].to_numpy(dtype=bool)
    print(f"school equity group (primary-age need ∩ school EARI): {int(equity_mask.sum())} douars, "
          f"{int(children[equity_mask].sum()):,} children")
    existing = demand["time_primary_school_winter_moderate_min"].to_numpy(dtype=float)
    weights = children * (1.0 + 0.5 * vuln)

    # Candidate sites: feasible sites not within 1 km of an existing school.
    cand = sites[sites["near_existing_school"] == 0].copy().reset_index(drop=True)
    if "eligible_for_r2" in cand.columns:
        before_cand = len(cand)
        cand = cand[cand["eligible_for_r2"] == 1].reset_index(drop=True)
        print(f"constraint filter: {len(cand)} of {before_cand} new school sites eligible")
    print(f"new school candidate sites: {len(cand)} (M2 score descriptive, not a gate)")

    mat = pd.read_parquet(matrix_path)
    mat["site_id"] = mat["site_id"].astype(str)
    mat["douar_code"] = normalize_douar_code(mat["douar_code"])
    mat = mat[mat["site_id"].isin(cand["site_id"]) & mat["douar_code"].isin(demand["douar_code"])].copy()
    mat["j"] = mat["site_id"].map({s: i for i, s in enumerate(cand["site_id"])})
    mat = mat.dropna(subset=["j"])
    mat["j"] = mat["j"].astype(int)
    groups_sites = cand["commune_code"].astype(str).tolist()

    plan_rows: list[dict] = []
    site_rows: list[dict] = []
    map_plan = None
    for budget in (2_000_000, 4_000_000, 6_000_000):
        for threshold in (15, 30, 45):
            sub = mat[mat["time_winter_min"] <= threshold]
            cov_map = sub.groupby("douar_code")["j"].apply(list).to_dict()
            coverage_sets = [cov_map.get(d, []) for d in demand["douar_code"]]
            uncovered = existing > threshold
            weights_thr = weights * uncovered
            equity_idx_thr = np.where(equity_mask & uncovered)[0].tolist()
            eq_total = sum(weights_thr[i] for i in equity_idx_thr)
            # Balanced = the midpoint of the equity coverage achieved by the
            # efficient and equity-first portfolios. A fixed 50% floor is
            # non-binding here: the efficient school portfolio already covers
            # most of the achievable vulnerable population.
            results = {
                "efficient": solve_mclp(
                    weights_thr.tolist(), coverage_sets, [cost_per_school] * len(cand),
                    budget, equity_indices=equity_idx_thr,
                    site_groups=groups_sites, max_per_group=1, time_limit_s=10.0, deterministic=True,
                ),
                "equity_first": solve_mclp(
                    weights_thr.tolist(), coverage_sets, [cost_per_school] * len(cand),
                    budget, equity_indices=equity_idx_thr, equity_first=True,
                    site_groups=groups_sites, max_per_group=1, time_limit_s=10.0, deterministic=True,
                ),
            }
            eq_floor = (
                0.5 * (results["efficient"].equity_weight + results["equity_first"].equity_weight) / eq_total
                if eq_total > 0 else 0.0
            )
            results["balanced"] = solve_mclp(
                weights_thr.tolist(), coverage_sets, [cost_per_school] * len(cand),
                budget, equity_indices=equity_idx_thr, equity_min_fraction=eq_floor,
                site_groups=groups_sites, max_per_group=1, time_limit_s=10.0, deterministic=True,
            )
            for plan_name in ("efficient", "balanced", "equity_first"):
                res = results[plan_name]
                selected = cand.iloc[res.selected].copy()
                site_time = (
                    mat[mat["j"].isin(res.selected)]
                    .groupby("douar_code")["time_winter_min"].min()
                    .reindex(demand["douar_code"]).to_numpy(dtype=float)
                )
                after = np.where(np.isfinite(site_time), np.minimum(existing, site_time), existing)
                before_cov = existing <= threshold
                after_cov = after <= threshold
                children_reached = float(children[(after_cov) & (~before_cov)].sum())
                people_reached = float(pop[(after_cov) & (~before_cov)].sum())
                plan_id = f"{plan_name}_{int(budget / 1e6)}M_{threshold}min"
                plan_rows.append({
                    "plan_id": plan_id,
                    "objective": plan_name,
                    "demand_confidence": args.confidence,
                    "equity_group": "primary_age_intersection_school_eari",
                    "budget_mad": budget,
                    "threshold_min": threshold,
                    "sites_selected": len(res.selected),
                    "cost_used_mad": len(res.selected) * cost_per_school,
                    "coverage_before_pct": weighted_pct(before_cov, children),
                    "coverage_after_pct": weighted_pct(after_cov, children),
                    "coverage_gain_pp": weighted_pct(after_cov, children) - weighted_pct(before_cov, children),
                    "children_reached": children_reached,
                    "people_reached": people_reached,
                    "cost_per_child_mad": (len(res.selected) * cost_per_school / children_reached) if children_reached > 0 else None,
                    "uncovered_children_before": int(children[~before_cov].sum()),
                    "uncovered_children_after": int(children[~after_cov].sum()),
                    "most_vulnerable_before_pct": group_pct(before_cov, equity_mask, children),
                    "most_vulnerable_after_pct": group_pct(after_cov, equity_mask, children),
                    "vulnerable_children_newly_covered": int(children[equity_mask & (~before_cov) & after_cov].sum()),
                    "mean_time_before_min": float(np.average(existing, weights=children)),
                    "mean_time_after_min": float(np.average(after, weights=children)),
                    "selected_site_ids": ";".join(selected["site_id"].tolist()),
                    "selected_communes": ";".join(sorted(selected["commune_name_fr"].dropna().unique().tolist())),
                    "status": res.status,
                })
                for _, s in selected.iterrows():
                    site_rows.append({
                        "plan_id": plan_id,
                        "site_id": s["site_id"],
                        "commune_code": s["commune_code"],
                        "commune_name_fr": s["commune_name_fr"],
                        "lon": s["lon"], "lat": s["lat"],
                        "school_suitability": s["school_suitability"],
                        "dist_nearest_primary_school_km": s["dist_nearest_primary_school_km"],
                        "cost_mad": cost_per_school,
                        **{
                            c: s[c] for c in (
                                "constraint_status", "in_protected_area_osm",
                                "in_forest_osm", "flood_zone_100yr_jrc",
                                "flood_zone_500yr_jrc", "dist_river_m",
                            ) if c in selected.columns
                        },
                    })
                if len(res.selected) > 0:
                    preferred = plan_name == "balanced" and budget == 4_000_000 and threshold == 30
                    if map_plan is None or preferred:
                        map_plan = (plan_id, selected, after_cov, threshold)

    plans = pd.DataFrame(plan_rows)
    site_columns = [
        "plan_id", "site_id", "commune_code", "commune_name_fr", "lon", "lat",
        "school_suitability", "dist_nearest_primary_school_km", "cost_mad",
        "constraint_status", "in_protected_area_osm", "in_forest_osm",
        "flood_zone_100yr_jrc", "flood_zone_500yr_jrc", "dist_river_m",
    ]
    site_df = pd.DataFrame(site_rows, columns=site_columns)
    plans_name = scoped_name("school_plans", slug)
    sites_name = scoped_name("school_sites", slug)
    plans.to_csv(OUTPUT_DIR / "tables" / f"{plans_name}.csv", index=False, encoding="utf-8-sig")
    site_df.to_csv(OUTPUT_DIR / "tables" / f"{sites_name}.csv", index=False, encoding="utf-8-sig")
    extra = [c for c in ("eligible_for_r2", "constraint_status") if c in sites.columns]
    sites[["site_id", "commune_code", "commune_name_fr", "lon", "lat",
           "dist_nearest_primary_school_km", "near_existing_school", "school_suitability"] + extra + FEATURES].to_csv(
        OUTPUT_DIR / "tables" / f"{scoped_name('school_sites_scored', slug)}.csv", index=False, encoding="utf-8-sig"
    )
    sites.to_parquet(INTERIM_DIR / f"school_sites_{slug}_scored.parquet", index=False)

    pd.DataFrame([{
        "model": "spatial_cv", "auc": auc, "average_precision": ap,
        "n_pos": int(train.label.sum()), "n_neg": int((train.label == 0).sum()),
    }]).to_csv(OUTPUT_DIR / "tables" / f"{scoped_name('school_m2_cv', slug)}.csv", index=False, encoding="utf-8-sig")
    imp.to_csv(OUTPUT_DIR / "tables" / f"{scoped_name('school_m2_importance', slug)}.csv", index=False, encoding="utf-8-sig")

    metrics = {
        "label": "primary_school_presence",
        "n_positives": int(train.label.sum()),
        "n_pseudo_absences": int((train.label == 0).sum()),
        "spatial_cv": {"auc": auc, "average_precision": ap},
        "features": FEATURES,
        "importance_method": method,
        "demand": "HCP 7-12 population, allocated to douars by under-15 share",
        "note": "Presence model on existing primary schools; pseudo-absences are feasible sites >2 km away. Descriptive prior, not a gate.",
    }
    (model_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (model_dir / "features.json").write_text(json.dumps(FEATURES, indent=2), encoding="utf-8")

    # Map — balanced 4M / 30 min, standardized 300 dpi PNG + SVG
    if map_plan:
        plan_id, selected, after_cov, threshold = map_plan
        prov_only = prov[prov["province"].astype(str) == province]
        dem_map = demand.copy()
        dem_map["statut"] = np.where(
            after_cov, f"Couvert ≤ {threshold} min", f"Encore > {threshold} min"
        )
        dem_gdf = ensure_crs(
            gpd.GeoDataFrame(dem_map, geometry=gpd.points_from_xy(dem_map["lon"], dem_map["lat"]), crs="EPSG:4326")
        )
        sel = ensure_crs(
            gpd.GeoDataFrame(selected, geometry=gpd.points_from_xy(selected["lon"], selected["lat"]), crs="EPSG:4326")
        )
        schools_4326 = ensure_crs(schools.to_crs("EPSG:4326"))
        colors = {
            f"Couvert ≤ {threshold} min": "#009E73",
            f"Encore > {threshold} min": "#D55E00",
        }

        def draw(ax, communes_m, provinces_m, roads_m, hillshade):
            draw_base_context(ax, communes_m, provinces_m, roads_m, hillshade)
            draw_categorical_points(
                ax, dem_gdf, "statut", colors,
                legend_title=f"Demande localisée ({args.confidence})",
                markersize=9,
                order=list(colors),
            )
            schools_4326.plot(
                ax=ax, color="#0072B2", marker="^", markersize=24,
                alpha=0.85, zorder=8, label=f"École existante ({len(schools_4326)})",
            )
            sel.plot(
                ax=ax, color="#111827", marker="*", markersize=280,
                linewidth=0.8, zorder=9, label=f"Nouvelle école ({len(sel)})",
            )
            handles, labels = ax.get_legend_handles_labels()
            if handles:
                ax.legend(
                    handles=handles, labels=labels, loc="upper left",
                    frameon=True, framealpha=0.92, fontsize=8,
                    title="Écoles et demande", title_fontsize=8.5,
                )

        render_project_map(
            communes_gdf=prov_only,
            title=f"Scolarisation primaire — {province} — portefeuille {plan_id}",
            subtitle=(
                f"Seuil hiver ≤ {threshold} min ; budget 4 M MAD ; {len(sel)} école(s) ; "
                f"demande HCP 7–12 dans {len(demand)} douars localisés"
            ),
            sources_text="MENPS 2026, HCP RGPH 2024, OpenStreetMap, Copernicus DEM GLO-30 ; RifAccess Stages 05–14",
            out_stem=OUTPUT_DIR / "maps" / scoped_name("school_siting", slug),
            panel_draw_fns=[draw],
            dem_metric_path=INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif",
            figsize=(12, 10),
        )

    card = f"""# School siting — primary schools ({province})

**Purpose.** Extend the R2 method from health centres to primary schools.
The Stage 05b site×douar matrix is **tier-agnostic**, so it is reused directly.

**Demand.** HCP **7–12 population** by commune, allocated to douars by their
under-15 share (the census 7–12 cohort corresponds to ages 6–11). Commune
totals are exact HCP figures. Total: **{children.sum():,.0f} children**.

**Inventory.** {len(schools)} located official MENPS primary schools
(out of {n_off_total if "n_off_total" in locals() else len(schools)}; the others have no coordinates).

**Candidate sites.** {len(cand)} eligible sites at least 1 km from an official
primary school (of {len(sites)} total, after protected-area/flood constraints).
The M2 score is descriptive, not a gate.

**Model.** Presence model: {int(train.label.sum())} existing schools vs
{int((train.label == 0).sum())} pseudo-absences >2 km away. Spatial CV by
commune (5 folds): **AUC {auc:.3f} / AP {ap:.3f}**.

**Baseline.** At **30 min** winter, **{weighted_pct(existing <= 30, children):.1f}%**
of children are covered; **{int(children[existing > 30].sum()):,}** are beyond.

**School EARI.** Primary access deficit + 0.20 × seasonal penalty, amplified
by primary-age need. Equity group: high primary-age need ∩ high school EARI.

**Scenarios.** 2/4/6 M MAD × 15/30/45 min × efficient/balanced/equity-first;
**2 M MAD per school [ASSUMPTION]**; one school per commune; demand is the
**{len(demand)} located douars** with official-school access
(`demand_confidence = {args.confidence}`); `--confidence high` is a sensitivity. **Balanced** is
the midpoint of the equity coverage achieved by the efficient and equity-first
portfolios (a fixed 50% floor is non-binding for schools).

**External check.** Routed time vs HCP self-reported distance is weak
(Spearman **0.081**); school access is not externally validated.

**Limits.** No classroom capacity, teachers or students in the MENPS file;
protected area and 100-year JRC flood are excluded, while forest/river/500-year
flood are flags. Demand uses the HCP 7–12 cohort; allocation to douars is by under-15 share.
Official school coordinates: {int(off["confidence"].eq("high").sum())} high /
{int(off["confidence"].eq("medium").sum())} medium /
{int(off["confidence"].eq("unlocated").sum())} unlocated. Desk validation only;
no field visits. Selected sites are options under a scenario.

**Files.**
`output/tables/school_plans.csv`, `school_sites.csv`,
`output/maps/school_siting.png`, `docs/school-siting.md`.
"""
    (model_dir / "CARD.md").write_text(card, encoding="utf-8")

    print("\n=== School M2 ===")
    print(f"spatial AUC {auc:.3f} | AP {ap:.3f} | {int(train.label.sum())} positives")
    print("\nTop features:")
    print(imp.head(6).to_string(index=False))
    print("\n=== School R2 (30 min) ===")
    show = plans[plans["threshold_min"] == 30]
    print(show[["plan_id", "coverage_before_pct", "coverage_after_pct", "coverage_gain_pp",
                "children_reached", "cost_per_child_mad", "vulnerable_children_newly_covered",
                "sites_selected"]].round(2).to_string(index=False))
    print(f"\nwrote {OUTPUT_DIR / 'tables' / f'{plans_name}.csv'}")
    print(f"wrote {OUTPUT_DIR / 'maps' / (scoped_name('school_siting', slug) + '.png')}")


if __name__ == "__main__":
    main()
