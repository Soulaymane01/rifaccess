#!/usr/bin/env python3
"""Stage 10 — M2 site suitability model for a province (TTH scale-up).

Trains a presence model on existing health centres versus pseudo-absences
sampled from the feasible candidate sites. The output is a **feasibility
prior**, not the final siting decision; the constrained optimizer chooses.

The site×douar travel-time matrix is a separate Stage 05 dependency. This
script does not need it.

Outputs
-------
data/interim/candidate_sites_<slug>_scored.parquet
output/tables/m2_suitability_cv[_<slug>].csv
output/tables/m2_suitability_sites[_<slug>].csv
output/maps/m2_suitability[_<slug>].png + .svg
models/m2_site_suitability[_<slug>]/{model.txt,features.json,metrics.json,CARD.md}

Usage
-----
python pipelines/10_m2_suitability.py --province Chefchaouen
python pipelines/10_m2_suitability.py --province "Al Hoceima"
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
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.cartography import (
    draw_base_context,
    draw_classed_points,
    ensure_crs,
    render_project_map,
)  # noqa: E402
from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR, RAW_DIR  # noqa: E402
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


def sample_raster(arr, transform, x, y, nodata=None):
    inv = ~transform
    cols, rows = inv * (x, y)
    r = np.rint(rows).astype(int); c = np.rint(cols).astype(int)
    h, w = arr.shape
    valid = (r >= 0) & (r < h) & (c >= 0) & (c < w)
    out = np.full(len(x), np.nan)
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    TABLES = OUTPUT_DIR / "tables"
    MAPS = OUTPUT_DIR / "maps"
    MODEL_DIR = MODELS_DIR / scoped_name("m2_site_suitability", slug)
    for p in (TABLES, MAPS, MODEL_DIR):
        p.mkdir(parents=True, exist_ok=True)

    cand = pd.read_parquet(INTERIM_DIR / f"candidate_sites_{slug}.parquet")
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    communes["commune_code"] = communes["commune_code"].astype(str)
    prov = communes[communes["province"].astype(str) == province].copy()
    if prov.empty:
        raise ValueError(f"Province {province!r} not found")
    prov_m = prov.to_crs(METRIC)

    # Existing health centres in the province (bundle handoff). Unlocated
    # facilities are never imputed; they are counted and reported separately.
    fac_all = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac_all = fac_all[
        (fac_all["type"] == "health_centre")
        & (fac_all["province"].astype(str) == province)
    ].copy()
    n_hc_total = len(fac_all)
    fac = fac_all[fac_all.geometry.notna()].copy()
    hc = fac.to_crs(METRIC).copy()
    if hc.empty:
        raise ValueError(f"No located health centres for {province!r}")
    n_hc_located = len(hc)
    n_hc_unlocated = n_hc_total - n_hc_located
    hx = hc.geometry.x.to_numpy(); hy = hc.geometry.y.to_numpy()
    print(f"existing health centres: {n_hc_located} located / {n_hc_total} total ({n_hc_unlocated} unlocated)")

    # Terrain and road features at positive sites
    with rasterio.open(INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif") as src:
        dem = src.read(1).astype(float); dem[dem == src.nodata] = np.nan
        transform, shape = src.transform, dem.shape
    with rasterio.open(INTERIM_DIR / "rasters" / f"{slug}_slope.tif") as src:
        slope = src.read(1).astype(float); slope[slope == src.nodata] = np.nan

    bbox = tuple(prov.to_crs("EPSG:4326").total_bounds)
    roads = gpd.read_file(RAW_DIR / "osm" / "morocco-latest.osm.pbf", layer="lines",
                          bbox=bbox, where="highway IS NOT NULL")
    roads = roads[roads["highway"].isin(DRIVABLE)].to_crs(METRIC).explode(index_parts=False)
    if "other_tags" in roads.columns:
        unpaved = roads["other_tags"].fillna("").astype(str).str.contains(UNPAVED_RE)
        roads["is_paved"] = roads["highway"].isin(PAVED) & ~unpaved
    else:
        roads["is_paved"] = roads["highway"].isin(PAVED)

    def road_distance(gdf):
        if gdf.empty:
            return np.full(shape, np.inf)
        mask = rasterize(((g, 1) for g in gdf.geometry if g is not None),
                         out_shape=shape, transform=transform, fill=0, all_touched=True, dtype="uint8")
        return distance_transform_edt(mask == 0, sampling=30.0)

    d_all = road_distance(roads)
    d_paved = road_distance(roads[roads["is_paved"]])

    # Population and settlement context
    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    douars = douars[
        (douars["province_fr"] == province) & douars.geometry.notna()
    ].to_crs(METRIC)
    dcoords = np.column_stack([douars.geometry.x, douars.geometry.y])
    dtree = cKDTree(dcoords)
    dpop = douars["population"].to_numpy(dtype=float)

    def context(x, y):
        pts = np.column_stack([x, y])
        out = {}
        for r in (5, 10, 15):
            idx = dtree.query_ball_point(pts, r=r * 1000)
            out[f"pop_{r}km"] = np.array([dpop[np.asarray(ii, dtype=int)].sum() for ii in idx])
        out["dist_nearest_douar_km"] = dtree.query(pts, k=1)[0] / 1000.0
        cent = prov_m.geometry.representative_point()
        cmap = dict(zip(prov_m["commune_code"], zip(cent.x, cent.y)))
        # Assign each point to its commune
        pts_gdf = gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=METRIC)
        joined = gpd.sjoin(pts_gdf, prov_m[["commune_code", "geometry"]], how="left", predicate="within")
        codes = joined["commune_code"].to_numpy()
        cx = np.array([cmap.get(str(c), (np.nan, np.nan))[0] for c in codes])
        cy = np.array([cmap.get(str(c), (np.nan, np.nan))[1] for c in codes])
        out["dist_commune_centroid_km"] = np.hypot(x - cx, y - cy) / 1000.0
        out["commune_code"] = codes
        return out

    pos = pd.DataFrame({
        "site_id": [f"HC-{i:03d}" for i in range(len(hc))],
        "elevation_m": sample_raster(dem, transform, hx, hy),
        "slope_pct": sample_raster(slope, transform, hx, hy) * 100.0,
        "dist_road_m": sample_raster(d_all, transform, hx, hy),
        "dist_paved_road_m": sample_raster(d_paved, transform, hx, hy),
        "label": 1,
    })
    pos_ctx = context(hx, hy)
    for k, v in pos_ctx.items():
        pos[k] = v

    # Pseudo-absences: feasible sites at least 2 km from any existing health centre
    neg_pool = cand[cand["dist_nearest_health_km"] > 2.0].copy()
    if neg_pool.empty:
        raise ValueError(f"{province}: no candidate site is more than 2 km from an existing health centre; M2 cannot form pseudo-absences")
    n_neg = min(320, len(neg_pool))
    neg = neg_pool.sample(n=n_neg, random_state=42).copy()
    neg["label"] = 0

    train = pd.concat([pos[FEATURES + ["label", "commune_code"]],
                       neg[FEATURES + ["label", "commune_code"]]], ignore_index=True)
    train[FEATURES] = train[FEATURES].apply(pd.to_numeric, errors="coerce")
    train = train.dropna(subset=["commune_code"]).reset_index(drop=True)
    if train["label"].nunique() < 2:
        raise ValueError(f"{province}: training data contains only one class after commune assignment")
    print(f"training rows: {len(train)} ({train.label.sum()} positives, {(train.label==0).sum()} pseudo-absences)")
    train.to_parquet(INTERIM_DIR / f"{scoped_name('m2_health_training', slug)}.parquet", index=False)

    X = train[FEATURES]; y = train["label"].to_numpy(); groups = train["commune_code"].to_numpy()
    n_groups = int(train["commune_code"].nunique())
    n_splits = min(5, n_groups, int(train.label.sum()), int((train.label == 0).sum()))
    if n_splits < 2:
        raise ValueError(f"{province}: cannot form spatial CV folds (groups={n_groups}, positives={int(train.label.sum())})")
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=42)
    oof = np.full(len(train), np.nan)
    for tr, te in sgkf.split(X, y, groups):
        model = make_model(); model.fit(X.iloc[tr], y[tr])
        oof[te] = model.predict_proba(X.iloc[te])[:, 1]

    mask = np.isfinite(oof)
    auc = float(roc_auc_score(y[mask], oof[mask]))
    ap = float(average_precision_score(y[mask], oof[mask]))

    # Random CV contrast
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    oof_r = np.full(len(train), np.nan)
    for tr, te in skf.split(X, y):
        model = make_model(); model.fit(X.iloc[tr], y[tr])
        oof_r[te] = model.predict_proba(X.iloc[te])[:, 1]
    auc_r = float(roc_auc_score(y, oof_r))
    ap_r = float(average_precision_score(y, oof_r))

    final = make_model(); final.fit(X, y)
    final.booster_.save_model(str(MODEL_DIR / "model.txt"))
    cand = cand.copy()
    cand["suitability"] = final.predict_proba(cand[FEATURES])[:, 1]

    # SHAP reasons
    try:
        import shap
        expl = shap.TreeExplainer(final)
        sv = expl.shap_values(cand[FEATURES])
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

    metrics = {
        "label": "health_centre_presence",
        "n_positives": int(train.label.sum()),
        "n_health_centres_total": int(n_hc_total),
        "n_health_centres_located": int(n_hc_located),
        "n_health_centres_unlocated": int(n_hc_unlocated),
        "n_pseudo_absences": int((train.label == 0).sum()),
        "n_splits": int(n_splits),
        "spatial_cv": {"auc": auc, "average_precision": ap},
        "random_cv": {"auc": auc_r, "average_precision": ap_r},
        "features": FEATURES,
        "importance_method": method,
        "note": "Presence model on existing health centres; pseudo-absences are feasible sites >2 km away. This is a feasibility prior, not an optimality label.",
    }
    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (MODEL_DIR / "features.json").write_text(json.dumps(FEATURES, indent=2), encoding="utf-8")
    pd.DataFrame([{
        "model": "spatial_cv", "auc": auc, "average_precision": ap,
        "n_pos": int(train.label.sum()), "n_neg": int((train.label == 0).sum()),
    }, {
        "model": "random_cv", "auc": auc_r, "average_precision": ap_r,
        "n_pos": int(train.label.sum()), "n_neg": int((train.label == 0).sum()),
    }]).to_csv(TABLES / f"{scoped_name('m2_suitability_cv', slug)}.csv", index=False, encoding="utf-8-sig")
    imp.to_csv(TABLES / f"{scoped_name('m2_suitability_importance', slug)}.csv", index=False, encoding="utf-8-sig")
    cand[["site_id", "commune_code", "commune_name_fr", "lon", "lat", "suitability"] + FEATURES].to_csv(
        TABLES / f"{scoped_name('m2_suitability_sites', slug)}.csv", index=False, encoding="utf-8-sig"
    )
    cand.to_parquet(INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet", index=False)

    # Map — standardized 300 dpi PNG + SVG
    cg = ensure_crs(
        gpd.GeoDataFrame(cand, geometry=gpd.points_from_xy(cand["lon"], cand["lat"]), crs="EPSG:4326")
    )
    top = cg.nlargest(20, "suitability")
    boundaries = [0.0, 0.2, 0.4, 0.6, 0.8, 0.9, 0.95, 1.0]

    def draw(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m, hillshade)
        draw_classed_points(
            ax, cg, "suitability", boundaries,
            cmap_name="YlOrBr",
            legend_title="Prior de présence M2",
            unit="",
            markersize=16,
            fmt="%.2f",
        )
        top.plot(
            ax=ax, facecolor="none", edgecolor="#111827",
            markersize=46, linewidth=1.0, zorder=8, label="Top 20 (contour noir)",
        )
        if len(hc):
            ensure_crs(hc.to_crs("EPSG:4326")).plot(
                ax=ax, color="#0072B2", marker="+", markersize=55,
                linewidth=1.1, zorder=8, label="Centre de santé existant",
            )

    prov_only = prov[prov["province"].astype(str) == province]
    render_project_map(
        communes_gdf=prov_only,
        title=f"{province} — prior de faisabilité des sites M2",
        subtitle=(
            f"Modèle de présence sur {int(train.label.sum())} centres existants vs "
            f"{int((train.label==0).sum())} pseudo-absences ; n = {len(cand):,} sites candidats"
        ),
        sources_text="HCP RGPH 2024, OpenStreetMap, Copernicus DEM GLO-30 ; RifAccess Stage 10",
        out_stem=MAPS / scoped_name("m2_suitability", slug),
        panel_draw_fns=[draw],
        dem_metric_path=INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif",
        figsize=(12, 10),
    )

    n_hc_caveat = ""
    if n_hc_located < 8:
        n_hc_caveat = (
            f"**Small-sample caveat.** Only {n_hc_located} located health centres are "
            f"available for {province}; the spatial CV is unstable and should not be "
            "read as a reliable performance estimate. The scored sites remain a "
            "desk-screening prior only.\n\n"
        )
    ouezzane_caveat = ""
    if slug == "ouezzane":
        ouezzane_caveat = (
            "**Coverage caveat.** Only 20 / 509 douars in Ouezzane have coordinates "
            "(3.9%); the candidate grid and pseudo-absences are not representative "
            "of the whole province.\n\n"
        )

    card = f"""# M2 — Site suitability model ({province})

**Purpose.** Score candidate sites for a health centre. This is a **feasibility
prior**, not the final siting decision. The constrained optimizer selects.

**Labels.** {n_hc_located} located health centres (positive) out of
{n_hc_total} in the province; {n_hc_unlocated} unlocated health centres are
excluded and never imputed. {int((train.label==0).sum())} feasible candidate
sites more than 2 km from any located health centre form the pseudo-absences.

**Features.** Terrain, road distance, population context, distance to the
nearest douar and commune centroid. Distance to the nearest existing health
centre is excluded (leakage).

**Validation.** StratifiedGroupKFold by commune ({n_splits} folds, capped by
the available commune groups and class counts). Random CV is shown only as a
contrast.

| CV | AUC | Average precision |
|---|---:|---:|
| Spatial (headline) | {auc:.3f} | {ap:.3f} |
| Random (contrast) | {auc_r:.3f} | {ap_r:.3f} |

**Limitations.** Existing facilities were not placed by an optimizer; the model
learns historical feasibility, not optimality. R2 excludes protected areas and
the JRC 100-year flood; forest, river proximity and the 500-year flood are
flags. Legal land/forest tenure is not modelled. The pseudo-absences are a
sample of feasible sites, not confirmed non-sites.
{n_hc_caveat}{ouezzane_caveat}

**Use.** Filter implausible sites and explain feasibility. The optimizer makes
the normative choice under budget and equity constraints.
"""
    (MODEL_DIR / "CARD.md").write_text(card, encoding="utf-8")

    print("\n=== M2 suitability CV ===")
    print(f"spatial: AUC {auc:.3f} | AP {ap:.3f} | positives {int(train.label.sum())} | negatives {int((train.label==0).sum())}")
    print(f"random:  AUC {auc_r:.3f} | AP {ap_r:.3f}")
    print("\nTop features:")
    print(imp.head(8).to_string(index=False))
    print(f"\nwrote {MODEL_DIR / 'CARD.md'}")
    print(f"wrote {MAPS / (scoped_name('m2_suitability', slug) + '.png')}")


if __name__ == "__main__":
    main()
