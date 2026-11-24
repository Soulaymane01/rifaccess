#!/usr/bin/env python3
"""Stage 14 (Platform + ML) — Regional M1 inference across all 3,017 TTH douars.

Trains the M1 LightGBM surrogate on the 792 Chefchaouen pilot douars using
GroupKFold by commune and conformal 80% interval calibration (D-011), then
runs inference across all 3,017 geolocated douars in Tanger-Tétouan-Al Hoceima
without overwriting Stage 05 GIS observations.

Strictly enforces the M1 leakage guard (docs/m1-baseline.md §2):
- Uses only terrain/spatial-context/HCP-road/confidence features available region-wide.
- Excludes direct service distances (dist_health_centre_km) and all GIS access times.

Outputs
-------
output/tables/m1_predictions_tth.csv
models/m1_village_access/regional_metrics.json
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from scipy.stats import spearmanr
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR, load_parameters  # noqa: E402

RANDOM_STATE = 42


def make_model(**kwargs) -> lgb.LGBMRegressor:
    params = dict(
        n_estimators=400,
        learning_rate=0.04,
        num_leaves=31,
        min_child_samples=20,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        random_state=RANDOM_STATE,
        n_jobs=-1,
        verbose=-1,
    )
    params.update(kwargs)
    return lgb.LGBMRegressor(**params)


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

    # Spatial context: population within 5, 10, 15 km using cKDTree
    coords = np.column_stack([d_m.geometry.x, d_m.geometry.y])
    pops = d_m["population"].fillna(0).to_numpy(dtype=float)
    tree = cKDTree(coords)
    for radius_km in (5, 10, 15):
        idxs = tree.query_ball_point(coords, r=radius_km * 1000.0)
        d_m[f"population_{radius_km}km"] = [float(pops[i].sum()) for i in idxs]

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

    d_m["dist_commune_centroid_km"] = np.hypot(
        d_m.geometry.x - d_m["centroid_x"].fillna(d_m.geometry.x),
        d_m.geometry.y - d_m["centroid_y"].fillna(d_m.geometry.y),
    ) / 1000.0

    # HCP missing flag & demographics
    d_m["hcp_missing"] = d_m["dist_paved_road_km"].isna().astype(int)

    # Confidence & geolocation method one-hot flags
    for tier in ("high", "medium", "low"):
        d_m[f"conf_{tier}"] = (d_m["confidence"].astype(str).str.lower() == tier).astype(int)

    methods = (
        "commune_interior_fallback",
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
        "hcp_missing",
        "dist_paved_road_km",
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
        "conf_low",
        "geo_commune_interior_fallback",
        "geo_osm_exact_ar",
        "geo_osm_fraction_ar",
        "geo_osm_fuzzy_ar",
        "geo_osm_substring_ar",
    ]
    return pd.DataFrame(d_m.drop(columns=["geometry"])), feature_cols


def compute_metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    return {
        "n": int(len(y)),
        "mae": float(mean_absolute_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "medae": float(median_absolute_error(y, pred)),
        "r2": float(r2_score(y, pred)),
        "spearman": float(spearmanr(y, pred).statistic),
        "bias": float(np.mean(pred - y)),
    }


def main() -> int:
    params = load_parameters()
    metric_crs = params.get("project", {}).get("crs_metric", "EPSG:32630")

    douars_path = INTERIM_DIR / "douars_geolocated.parquet"
    communes_path = INTERIM_DIR / "osm" / "tth_communes.gpkg"
    train_labels_path = OUTPUT_DIR / "handoff" / "r1_villages.csv"

    for p in (douars_path, communes_path, train_labels_path):
        if not p.exists():
            print(f"[ERROR] Required input missing: {p}")
            return 1

    print("Loading TTH douars, communes, and Chefchaouen Stage 05 labels...")
    douars = gpd.read_parquet(douars_path)
    communes = gpd.read_file(communes_path)
    labels = pd.read_csv(train_labels_path, dtype={"douar_code": str})
    labels["douar_code"] = labels["douar_code"].astype(str).str.zfill(13)

    df_feat, feature_cols = build_regional_features(douars, communes, metric_crs=metric_crs)

    # Merge training labels (Chefchaouen only)
    df_feat = df_feat.merge(
        labels[["douar_code", "time_health_winter_min"]].rename(
            columns={"time_health_winter_min": "y_true_winter_health_min"}
        ),
        on="douar_code",
        how="left",
    )

    train_mask = df_feat["y_true_winter_health_min"].notna()
    train_df = df_feat[train_mask].reset_index(drop=True)
    print(f"Training set: {len(train_df)} Chefchaouen douars; Inference universe: {len(df_feat)} TTH douars.")

    X_train = train_df[feature_cols]
    y_train = train_df["y_true_winter_health_min"].to_numpy(dtype=float)
    groups = train_df["commune_code"].to_numpy()

    # 1. Spatial GroupKFold CV & conformal interval calibration (D-011)
    gkf = GroupKFold(n_splits=5)
    oof_pred = np.zeros(len(train_df))
    oof_q10 = np.zeros(len(train_df))
    oof_q90 = np.zeros(len(train_df))

    for tr_idx, te_idx in gkf.split(X_train, y_train, groups):
        m_med = make_model(objective="regression_l1")
        m_med.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        oof_pred[te_idx] = np.maximum(0.0, m_med.predict(X_train.iloc[te_idx]))

        m_q10 = make_model(objective="quantile", alpha=0.1)
        m_q90 = make_model(objective="quantile", alpha=0.9)
        m_q10.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        m_q90.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        oof_q10[te_idx] = m_q10.predict(X_train.iloc[te_idx])
        oof_q90[te_idx] = m_q90.predict(X_train.iloc[te_idx])

    # Conformal calibration on out-of-fold residuals
    n = len(y_train)
    scores = np.maximum(oof_q10 - y_train, y_train - oof_q90)
    conformal_q = float(np.quantile(scores, min(1.0, 0.80 * (1.0 + 1.0 / n))))

    cal_q10_oof = np.maximum(0.0, oof_q10 - conformal_q)
    cal_q90_oof = np.maximum(cal_q10_oof, oof_q90 + conformal_q)
    oof_coverage = float(np.mean((y_train >= cal_q10_oof) & (y_train <= cal_q90_oof)))
    cv_metrics = compute_metrics(y_train, oof_pred)
    cv_metrics["interval_80_coverage"] = oof_coverage
    cv_metrics["conformal_pad_min"] = conformal_q
    print(f"Spatial GroupKFold CV: MAE={cv_metrics['mae']:.2f} min, R2={cv_metrics['r2']:.3f}, 80% coverage={oof_coverage:.1%}")

    # 2. Fit final models on all 792 training douars and predict for all 3,017 TTH douars
    final_med = make_model(objective="regression_l1").fit(X_train, y_train)
    final_q10 = make_model(objective="quantile", alpha=0.1).fit(X_train, y_train)
    final_q90 = make_model(objective="quantile", alpha=0.9).fit(X_train, y_train)

    X_all = df_feat[feature_cols]
    pred_all = np.maximum(0.0, final_med.predict(X_all))
    q10_all = np.maximum(0.0, final_q10.predict(X_all) - conformal_q)
    q90_all = np.maximum(q10_all, final_q90.predict(X_all) + conformal_q)

    # For Chefchaouen training rows, keep honest out-of-fold CV estimates to prevent overfitting illusion
    train_idx_global = df_feat.index[train_mask]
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

    out_csv = OUTPUT_DIR / "tables" / "m1_predictions_tth.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    metrics_path = MODELS_DIR / "m1_village_access" / "regional_metrics.json"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "train_rows": int(len(train_df)),
                "inference_rows": int(len(out_df)),
                "provinces_covered": int(out_df["province_fr"].nunique()),
                "features": feature_cols,
                "spatial_cv_metrics": cv_metrics,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Wrote {len(out_df)} regional M1 predictions across {out_df['province_fr'].nunique()} provinces to {out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
