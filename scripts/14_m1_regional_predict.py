#!/usr/bin/env python3
"""Stage 14 (Platform + ML) — Regional M1 inference across all 3,017 TTH douars.

Trains the M1 Ridge surrogate on the 580 located Chefchaouen pilot douars
using GroupKFold by commune and conformal 80% interval calibration (D-011),
then runs inference across the 1,939 located TTH douars and leaves the 1,078
unlocated douars at ``NaN``. Stage 05 GIS observations are never overwritten.

Strictly enforces the M1 leakage guard (docs/m1-baseline.md §2):
- Uses only terrain/spatial-context/HCP-road/confidence features available region-wide.
- Excludes direct service distances (dist_health_centre_km) and all GIS access times.

Outputs
-------
output/tables/m1_predictions_regional_tth.csv
models/m1_village_access_tth_regional/regional_metrics.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.stats import spearmanr
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

RANDOM_STATE = 42


def make_model() -> object:
    """Regional M1: median imputation + scaling + Ridge(alpha=10).

    The regional feature set is smaller than the pilot M1 (no terrain or OSM
    road distances), so the model is a screening surrogate, not a replacement
    for Stage 05.
    """
    return make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        Ridge(alpha=10.0),
    )


def build_regional_features(
    douars: gpd.GeoDataFrame,
    communes: gpd.GeoDataFrame,
    metric_crs: str = "EPSG:32630",
) -> tuple[pd.DataFrame, list[str]]:
    """Compute non-leaking regional features for all 3,017 TTH douars in metric CRS."""
    d_m = douars.to_crs(metric_crs).copy()
    c_m = communes.to_crs(metric_crs).copy()

    d_m["douar_code"] = d_m["douar_code"].astype(str).str.split(".").str[0].str.strip().str.zfill(13)
    d_m["commune_code"] = d_m["commune_code"].astype(str).str.strip()
    c_m["commune_code"] = c_m["commune_code"].astype(str).str.strip()

    # Spatial context: population within 5, 10, 15 km using cKDTree.
    # Unlocated douars have geometry=None and keep NaN context.
    located = d_m.geometry.notna().to_numpy()
    loc_pos = np.where(located)[0]
    for radius_km in (5, 10, 15):
        d_m[f"population_{radius_km}km"] = np.nan
    if len(loc_pos):
        coords = np.column_stack([
            d_m.geometry.x.to_numpy()[loc_pos],
            d_m.geometry.y.to_numpy()[loc_pos],
        ])
        pops = d_m["population"].fillna(0).to_numpy(dtype=float)
        tree = cKDTree(coords)
        for radius_km in (5, 10, 15):
            idxs = tree.query_ball_point(coords, r=radius_km * 1000.0)
            values = np.full(len(d_m), np.nan)
            values[loc_pos] = [float(pops[i].sum()) for i in idxs]
            d_m[f"population_{radius_km}km"] = values

    # Commune-level context
    c_m["commune_area_km2"] = c_m.geometry.area / 1e6
    c_m["centroid_x"] = c_m.geometry.centroid.x
    c_m["centroid_y"] = c_m.geometry.centroid.y
    commune_counts = d_m.groupby("commune_code")["douar_code"].count().rename("commune_douar_count")

    c_info = c_m[["commune_code", "population_2024", "commune_area_km2", "centroid_x", "centroid_y"]].rename(
        columns={"population_2024": "commune_population"}
    )
    d_m = d_m.merge(c_info, on="commune_code", how="left")
    d_m = d_m.merge(commune_counts, on="commune_code", how="left")

    # Region-wide HCP demographic and secondary-road fields. These are real
    # census attributes for all 3,017 douars, not pilot-only or service times.
    hcp_path = INTERIM_DIR / "hcp_douars.csv"
    if hcp_path.exists():
        hcp = pd.read_csv(hcp_path, dtype={"douar_code": str})
        hcp["douar_code"] = hcp["douar_code"].astype(str).str.zfill(13)
        hcp_cols = [
            "douar_code", "share_under_15", "share_60_plus", "pop_15_plus",
            "dist_carrossable_road_km",
        ]
        d_m = d_m.merge(hcp[hcp_cols], on="douar_code", how="left")

    d_m["dist_commune_centroid_km"] = np.nan
    if len(loc_pos):
        dx = d_m.geometry.x.to_numpy()[loc_pos] - d_m["centroid_x"].to_numpy()[loc_pos]
        dy = d_m.geometry.y.to_numpy()[loc_pos] - d_m["centroid_y"].to_numpy()[loc_pos]
        d_m.loc[d_m.index[loc_pos], "dist_commune_centroid_km"] = np.hypot(dx, dy) / 1000.0

    # HCP missing flag & demographics
    d_m["hcp_missing"] = d_m["dist_paved_road_km"].isna().astype(int)

    # Confidence & geolocation method one-hot flags
    for tier in ("high", "medium", "unlocated"):
        d_m[f"conf_{tier}"] = (d_m["confidence"].astype(str).str.lower() == tier).astype(int)

    methods = (
        "hcp_official_xy",
        "unlocated",
        "osm_exact_ar",
        "osm_fraction_ar",
        "osm_fuzzy_ar",
        "osm_substring_ar",
    )
    for m in methods:
        d_m[f"geo_{m}"] = (d_m["geolocation_method"].astype(str) == m).astype(int)

    feature_cols = [
        "population",
        "households",
        "share_under_15",
        "share_60_plus",
        "pop_15_plus",
        "hcp_missing",
        "dist_paved_road_km",
        "dist_carrossable_road_km",
        "population_5km",
        "population_10km",
        "population_15km",
        "dist_commune_centroid_km",
        "commune_population",
        "commune_area_km2",
        "commune_douar_count",
        "confidence_score",
        "conf_high",
        "conf_medium",
        "conf_unlocated",
        "geo_hcp_official_xy",
        "geo_unlocated",
        "geo_osm_exact_ar",
        "geo_osm_fraction_ar",
        "geo_osm_fuzzy_ar",
        "geo_osm_substring_ar",
    ]
    return pd.DataFrame(d_m.drop(columns=["geometry"])), feature_cols


def compute_metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    rank = float("nan")
    if np.std(y) > 0 and np.std(pred) > 0:
        rank = float(spearmanr(y, pred).statistic)
    return {
        "n": int(len(y)),
        "mae": float(mean_absolute_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "medae": float(median_absolute_error(y, pred)),
        "r2": float(r2_score(y, pred)),
        "spearman": rank,
        "bias": float(np.mean(pred - y)),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="TTH", help="TTH (default) or a province name.")
    ap.add_argument("--labels", default=None)
    ap.add_argument("--output", default=None)
    ap.add_argument("--model-dir", default=None)
    args = ap.parse_args()
    province = args.province
    slug = "tth" if province.upper() == "TTH" else province_slug(province)
    train_labels_path = (
        Path(args.labels)
        if args.labels
        else (
            INTERIM_DIR / "r1_m1_tth.parquet"
            if slug == "tth"
            else INTERIM_DIR / f"r1_m1_{slug}.parquet"
        )
    )
    out_csv = (
        Path(args.output)
        if args.output
        else (
            OUTPUT_DIR / "tables" / "m1_predictions_regional_tth.csv"
            if slug == "tth"
            else OUTPUT_DIR / "tables" / f"{scoped_name('m1_predictions', slug)}_regional.csv"
        )
    )
    model_dir = (
        Path(args.model_dir)
        if args.model_dir
        else MODELS_DIR / (
            scoped_name("m1_village_access", slug) + "_regional"
            if slug != "tth"
            else "m1_village_access_tth_regional"
        )
    )
    metrics_path = model_dir / "regional_metrics.json"

    params = load_parameters()
    metric_crs = params.get("project", {}).get("crs_metric", "EPSG:32630")

    douars_path = INTERIM_DIR / "douars_geolocated.parquet"
    communes_path = INTERIM_DIR / "osm" / "tth_communes.gpkg"

    for p in (douars_path, communes_path, train_labels_path):
        if not p.exists():
            print(f"[ERROR] Required input missing: {p}")
            return 1

    print(f"Loading TTH douars, communes, and Stage 05 labels from {train_labels_path}...")
    douars = gpd.read_parquet(douars_path)
    communes = gpd.read_file(communes_path)
    if train_labels_path.suffix == ".parquet":
        labels = pd.read_parquet(train_labels_path)
        if "y_true_winter_health_min" not in labels.columns:
            labels = labels.rename(columns={"time_health_winter_min": "y_true_winter_health_min"})
    else:
        labels = pd.read_csv(train_labels_path, dtype={"douar_code": str})
        labels["douar_code"] = labels["douar_code"].astype(str).str.zfill(13)
        labels = labels.rename(columns={"time_health_winter_min": "y_true_winter_health_min"})
    labels["douar_code"] = labels["douar_code"].astype(str).str.zfill(13)

    df_feat, feature_cols = build_regional_features(douars, communes, metric_crs=metric_crs)

    # Merge Stage 05 GIS labels (all located TTH douars when --labels is the pooled table).
    df_feat = df_feat.merge(
        labels[["douar_code", "y_true_winter_health_min"]],
        on="douar_code",
        how="left",
    )

    train_mask = df_feat["y_true_winter_health_min"].notna()
    train_df = df_feat[train_mask].reset_index(drop=True)
    print(f"Training set: {len(train_df)} located douars; Inference universe: {len(df_feat)} TTH douars.")

    X_train = train_df[feature_cols]
    y_train = train_df["y_true_winter_health_min"].to_numpy(dtype=float)
    groups = train_df["commune_code"].to_numpy()

    # 1. Spatial GroupKFold CV & conformal interval calibration (D-011)
    gkf = GroupKFold(n_splits=5)
    oof_pred = np.full(len(train_df), np.nan)

    for tr_idx, te_idx in gkf.split(X_train, y_train, groups):
        model = make_model()
        model.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        oof_pred[te_idx] = np.maximum(0.0, model.predict(X_train.iloc[te_idx]))

    # Split-conformal 80% interval from absolute out-of-fold residuals.
    n = len(y_train)
    scores = np.abs(y_train - oof_pred)
    conformal_q = float(np.quantile(scores, min(1.0, 0.80 * (1.0 + 1.0 / n))))

    cal_q10_oof = np.maximum(0.0, oof_pred - conformal_q)
    cal_q90_oof = cal_q10_oof + 2.0 * conformal_q
    oof_coverage = float(np.mean((y_train >= cal_q10_oof) & (y_train <= cal_q90_oof)))
    cv_metrics = compute_metrics(y_train, oof_pred)
    cv_metrics["interval_80_coverage"] = oof_coverage
    cv_metrics["conformal_pad_min"] = conformal_q
    print(f"Spatial GroupKFold CV: MAE={cv_metrics['mae']:.2f} min, R2={cv_metrics['r2']:.3f}, 80% coverage={oof_coverage:.1%}")

    # 2. Fit the final model on all located training douars and predict for the
    #    1,939 located TTH douars; unlocated douars stay NaN.
    final_med = make_model().fit(X_train, y_train)

    # Predict only where a real coordinate exists; unlocated douars stay NaN.
    located_mask = (
        df_feat["lat"].notna()
        & df_feat["lon"].notna()
        & (df_feat["confidence"].astype(str).str.lower() != "unlocated")
    )
    pred_all = np.full(len(df_feat), np.nan)
    q10_all = np.full(len(df_feat), np.nan)
    q90_all = np.full(len(df_feat), np.nan)
    loc_idx = np.where(located_mask.to_numpy())[0]
    if len(loc_idx):
        X_all = df_feat.iloc[loc_idx][feature_cols]
        pred_all[loc_idx] = np.maximum(0.0, final_med.predict(X_all))
        q10_all[loc_idx] = np.maximum(0.0, pred_all[loc_idx] - conformal_q)
        q90_all[loc_idx] = q10_all[loc_idx] + 2.0 * conformal_q

    # For Chefchaouen training rows, keep honest out-of-fold CV estimates to prevent overfitting illusion
    train_idx_global = df_feat.index[train_mask & located_mask]
    pred_all[train_idx_global] = oof_pred
    q10_all[train_idx_global] = cal_q10_oof
    q90_all[train_idx_global] = cal_q90_oof

    out_df = pd.DataFrame({
        "douar_code": df_feat["douar_code"],
        "commune_code": df_feat["commune_code"],
        "commune_fr": df_feat["commune_fr"],
        "province_fr": df_feat["province_fr"],
        "confidence": df_feat["confidence"],
        "lat": df_feat["lat"],
        "lon": df_feat["lon"],
        "y_true_winter_health_min": df_feat["y_true_winter_health_min"],
        "m1_pred_cv": pred_all,
        "m1_q10_cv": q10_all,
        "m1_q90_cv": q90_all,
        "m1_residual": pred_all - df_feat["y_true_winter_health_min"],
        "m1_interval_width": q90_all - q10_all,
        "is_gis_observed": train_mask.astype(int),
    })

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "train_rows": int(len(train_df)),
                "inference_rows": int(len(out_df)),
                "located_predictions": int(np.isfinite(pred_all).sum()),
                "unlocated_predictions": int((~np.isfinite(pred_all)).sum()),
                "provinces_covered": int(out_df["province_fr"].nunique()),
                "features": feature_cols,
                "spatial_cv_metrics": cv_metrics,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Wrote {len(out_df)} regional M1 predictions across {out_df['province_fr'].nunique()} provinces to {out_csv}")
    print(f"Wrote metrics to {metrics_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
