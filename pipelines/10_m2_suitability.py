#!/usr/bin/env python3
"""Stage 10 — M2 site suitability model (Chefchaouen pilot).

Trains a presence model on existing health centres versus pseudo-absences
sampled from the feasible candidate sites. The output is a **feasibility
prior**, not the final siting decision; the constrained optimizer chooses.

The site×douar travel-time matrix is a separate Stage 05 dependency. This
script does not need it.

Outputs
-------
data/interim/candidate_sites_chefchaouen_scored.parquet
output/tables/m2_suitability_cv.csv
output/tables/m2_suitability_sites.csv
output/maps/m2_suitability.png
models/m2_site_suitability/{model.txt,features.json,metrics.json,CARD.md}
"""

from __future__ import annotations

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

from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR, RAW_DIR  # noqa: E402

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
    TABLES = OUTPUT_DIR / "tables"
    MAPS = OUTPUT_DIR / "maps"
    MODEL_DIR = MODELS_DIR / "m2_site_suitability"
    for p in (TABLES, MAPS, MODEL_DIR):
        p.mkdir(parents=True, exist_ok=True)

    cand = pd.read_parquet(INTERIM_DIR / "candidate_sites_chefchaouen.parquet")
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    communes["commune_code"] = communes["commune_code"].astype(str)
    prov = communes[communes["province"].astype(str) == "Chefchaouen"].copy()
    prov_m = prov.to_crs(METRIC)

    # Existing health centres in Chefchaouen (bundle handoff)
    fac = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    hc = fac[
        (fac["type"] == "health_centre")
        & fac["province"].astype(str).str.contains("Chefchaouen", case=False, na=False)
    ].to_crs(METRIC).copy()
    hx = hc.geometry.x.to_numpy(); hy = hc.geometry.y.to_numpy()
    print(f"existing health centres: {len(hc)}")

    # Terrain and road features at positive sites
    with rasterio.open(INTERIM_DIR / "rasters" / "chefchaouen_dem_30m.tif") as src:
        dem = src.read(1).astype(float); dem[dem == src.nodata] = np.nan
        transform, shape = src.transform, dem.shape
    with rasterio.open(INTERIM_DIR / "rasters" / "chefchaouen_slope.tif") as src:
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
    douars = douars[douars["province_fr"] == "Chefchaouen"].to_crs(METRIC)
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
    n_neg = min(320, len(neg_pool))
    neg = neg_pool.sample(n=n_neg, random_state=42).copy()
    neg["label"] = 0

    train = pd.concat([pos[FEATURES + ["label", "commune_code"]],
                       neg[FEATURES + ["label", "commune_code"]]], ignore_index=True)
    train[FEATURES] = train[FEATURES].apply(pd.to_numeric, errors="coerce")
    train = train.dropna(subset=["commune_code"]).reset_index(drop=True)
    print(f"training rows: {len(train)} ({train.label.sum()} positives, {(train.label==0).sum()} pseudo-absences)")
    train.to_parquet(INTERIM_DIR / "m2_health_training.parquet", index=False)

    X = train[FEATURES]; y = train["label"].to_numpy(); groups = train["commune_code"].to_numpy()
    sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)
    oof = np.full(len(train), np.nan)
    for tr, te in sgkf.split(X, y, groups):
        model = make_model(); model.fit(X.iloc[tr], y[tr])
        oof[te] = model.predict_proba(X.iloc[te])[:, 1]

    mask = np.isfinite(oof)
    auc = float(roc_auc_score(y[mask], oof[mask]))
    ap = float(average_precision_score(y[mask], oof[mask]))

    # Random CV contrast
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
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
        "n_pseudo_absences": int((train.label == 0).sum()),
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
    }]).to_csv(TABLES / "m2_suitability_cv.csv", index=False, encoding="utf-8-sig")
    imp.to_csv(TABLES / "m2_suitability_importance.csv", index=False, encoding="utf-8-sig")
    cand[["site_id", "commune_code", "commune_name_fr", "lon", "lat", "suitability"] + FEATURES].to_csv(
        TABLES / "m2_suitability_sites.csv", index=False, encoding="utf-8-sig"
    )
    cand.to_parquet(INTERIM_DIR / "candidate_sites_chefchaouen_scored.parquet", index=False)

    # Map: suitability, existing health centres, top 20
    fig, ax = plt.subplots(figsize=(12, 10))
    prov.plot(ax=ax, color="#F9FAFB", edgecolor="#9CA3AF", linewidth=0.8)
    cg = gpd.GeoDataFrame(cand, geometry=gpd.points_from_xy(cand["lon"], cand["lat"]), crs="EPSG:4326")
    cg.plot(ax=ax, column="suitability", cmap="YlGn", markersize=18, legend=True,
            legend_kwds={"label": "M2 suitability", "shrink": 0.6})
    top = cg.nlargest(20, "suitability")
    top.plot(ax=ax, facecolor="none", edgecolor="#111827", markersize=40, linewidth=1.0, label="Top 20")
    hc.to_crs("EPSG:4326").plot(ax=ax, color="#DC2626", marker="+", markersize=45, label="Existing health centre")
    ax.set_title(f"Chefchaouen — M2 site suitability ({len(cand)} candidate sites)", fontsize=14, weight="bold")
    ax.set_axis_off(); ax.legend(loc="lower left")
    fig.text(0.01, 0.01, "Presence model on existing health centres. Feasibility prior, not the final choice.",
             fontsize=8, color="#6B7280")
    plt.tight_layout()
    fig.savefig(MAPS / "m2_suitability.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    card = f"""# M2 — Site suitability model (Chefchaouen)

**Purpose.** Score candidate sites for a health centre. This is a **feasibility
prior**, not the final siting decision. The constrained optimizer selects.

**Labels.** {int(train.label.sum())} existing health centres (positive) vs
{int((train.label==0).sum())} feasible candidate sites more than 2 km from any
existing health centre (pseudo-absence).

**Features.** Terrain, road distance, population context, distance to the
nearest douar and commune centroid. Distance to the nearest existing health
centre is excluded (leakage).

**Validation.** StratifiedGroupKFold by commune (5 folds). Random CV is shown
only as a contrast.

| CV | AUC | Average precision |
|---|---:|---:|
| Spatial (headline) | {auc:.3f} | {ap:.3f} |
| Random (contrast) | {auc_r:.3f} | {ap_r:.3f} |

**Limitations.** Existing facilities were not placed by an optimizer; the model
learns historical feasibility, not optimality. R2 excludes protected areas and
the JRC 100-year flood; forest, river proximity and the 500-year flood are
flags. Legal land/forest tenure is not modelled. The pseudo-absences are a
sample of feasible sites, not confirmed non-sites.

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
    print(f"wrote {MAPS / 'm2_suitability.png'}")


if __name__ == "__main__":
    main()
