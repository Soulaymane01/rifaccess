#!/usr/bin/env python3
"""Stage 07 — M1 baseline: estimate winter access to a health centre.

Target
------
time_health_centre_winter_moderate_min (GIS-computed)

The model is a **surrogate**, not a source of truth. It learns to reproduce the
access engine from terrain, population, road access and spatial context, so it
can fill gaps where the GIS inputs are incomplete.

Validation
----------
GroupKFold by commune (5 folds). Random KFold is reported only as a contrast to
show spatial leakage; it is not the headline metric.

Outputs
-------
output/tables/m1_cv_metrics.csv
output/tables/m1_feature_importance.csv
output/tables/m1_predictions.csv
output/maps/m1_validation.png
models/m1_village_access/{model.txt,features.json,metrics.json,CARD.md}
data/interim/r1_m1_chefchaouen.parquet
docs/m1-baseline.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import lightgbm as lgb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.model_selection import GroupKFold, KFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR  # noqa: E402

TARGET = "time_health_centre_winter_moderate_min"
RANDOM_STATE = 42

TERRAIN = [
    "elevation_m", "slope_rise_run", "slope_pct",
    "cost_summer_spm", "cost_winter_mod_spm", "cost_winter_sev_spm",
    "walk_speed_summer_kmh",
]
POPULATION = [
    "population", "households", "share_under_15", "share_60_plus",
    "pop_15_plus", "vulnerability_pct", "hcp_missing",
]
ROAD_HCP = ["dist_paved_road_km", "dist_carrossable_road_km"]
ROAD_OSM = ["dist_osm_paved_km", "dist_osm_carrossable_km"]
CONTEXT = [
    "population_5km", "population_10km", "population_15km",
    "dist_commune_centroid_km", "commune_population",
    "commune_area_km2", "commune_douar_count",
]
CONFIDENCE = [
    "confidence_score", "conf_high", "conf_medium", "conf_low",
    "geo_commune_interior_fallback", "geo_osm_exact_ar", "geo_osm_fraction_ar",
    "geo_osm_fuzzy_ar", "geo_osm_substring_ar",
]


def metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    return {
        "n": int(len(y)),
        "mae": float(mean_absolute_error(y, pred)),
        "rmse": float(np.sqrt(mean_squared_error(y, pred))),
        "medae": float(median_absolute_error(y, pred)),
        "r2": float(r2_score(y, pred)),
        "spearman": float(spearmanr(y, pred).statistic),
        "bias": float(np.mean(pred - y)),
    }


def make_model(**kwargs) -> lgb.LGBMRegressor:
    params = dict(
        n_estimators=500,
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


def cv_predictions(df: pd.DataFrame, features: list[str], splitter, groups=None) -> dict:
    """Return out-of-fold predictions, quantiles and fold metrics."""
    X = df[features]
    y = df[TARGET].to_numpy()
    n = len(df)
    pred = np.full(n, np.nan)
    q10 = np.full(n, np.nan)
    q90 = np.full(n, np.nan)
    baseline = np.full(n, np.nan)
    fold_metrics = []

    split_iter = splitter.split(X, y, groups) if groups is not None else splitter.split(X, y)
    for train_idx, test_idx in split_iter:
        y_train = y[train_idx]
        model = make_model(objective="regression_l1")
        model.fit(X.iloc[train_idx], y_train)
        pred[test_idx] = model.predict(X.iloc[test_idx])
        baseline[test_idx] = float(np.median(y_train))

        q10_model = make_model(objective="quantile", alpha=0.10)
        q90_model = make_model(objective="quantile", alpha=0.90)
        q10_model.fit(X.iloc[train_idx], y_train)
        q90_model.fit(X.iloc[train_idx], y_train)
        q10[test_idx] = q10_model.predict(X.iloc[test_idx])
        q90[test_idx] = q90_model.predict(X.iloc[test_idx])

        fold_metrics.append(metrics(y[test_idx], pred[test_idx]))

    return {
        "pred": pred, "q10": q10, "q90": q90, "baseline": baseline,
        "metrics": metrics(y, pred), "baseline_metrics": metrics(y, baseline),
        "fold_metrics": fold_metrics,
        "coverage_80": float(np.mean((y >= q10) & (y <= q90))),
        "mean_interval_width": float(np.mean(q90 - q10)),
    }


def main() -> None:
    OUT = OUTPUT_DIR / "tables"
    MAPS = OUTPUT_DIR / "maps"
    MODEL_DIR = MODELS_DIR / "m1_village_access"
    OUT.mkdir(parents=True, exist_ok=True)
    MAPS.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(INTERIM_DIR / "features_chefchaouen.parquet")
    df["douar_code"] = normalize_douar_code(df["douar_code"])
    df["commune_code"] = df["commune_code"].astype(str)
    df = df[df[TARGET].notna()].reset_index(drop=True)
    y = df[TARGET].to_numpy()

    full_features = TERRAIN + POPULATION + ROAD_HCP + ROAD_OSM + CONTEXT + CONFIDENCE
    strict_features = TERRAIN + POPULATION + ROAD_HCP + CONTEXT + CONFIDENCE
    missing = [c for c in full_features if c not in df.columns]
    if missing:
        raise KeyError(f"Missing features: {missing}")

    groups = df["commune_code"].to_numpy()
    gkf = GroupKFold(n_splits=5)
    full = cv_predictions(df, full_features, gkf, groups)
    strict = cv_predictions(df, strict_features, gkf, groups)

    # Calibrate the 80% interval on out-of-fold residuals. The raw quantile
    # models under-cover, so we report both and use the calibrated one in R1.
    resid = y - full["pred"]
    q10_res, q90_res = np.quantile(resid, [0.10, 0.90])
    full["q10_cal"] = full["pred"] + q10_res
    full["q90_cal"] = full["pred"] + q90_res
    full["coverage_80_cal"] = float(np.mean((y >= full["q10_cal"]) & (y <= full["q90_cal"])))
    full["mean_interval_width_cal"] = float(np.mean(full["q90_cal"] - full["q10_cal"]))

    # Random CV is only a contrast: it leaks neighbouring douars.
    kf = KFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    random_cv = cv_predictions(df, full_features, kf)

    rows = []
    for name, res in [
        ("baseline_median", full["baseline_metrics"]),
        ("m1_full_spatial_cv", full["metrics"]),
        ("m1_strict_spatial_cv", strict["metrics"]),
        ("m1_full_random_cv", random_cv["metrics"]),
    ]:
        row = {"model": name, **res}
        rows.append(row)
    metrics_df = pd.DataFrame(rows)
    metrics_df.to_csv(OUT / "m1_cv_metrics.csv", index=False, encoding="utf-8-sig")

    # Final model on all data, for the SHAP explanation and deployment.
    final = make_model(objective="regression_l1")
    final.fit(df[full_features], df[TARGET])
    final.booster_.save_model(str(MODEL_DIR / "model.txt"))

    # SHAP (fall back to built-in importance if the explainer fails).
    try:
        import shap

        explainer = shap.TreeExplainer(final)
        sv = explainer.shap_values(df[full_features])
        sv = np.asarray(sv)
        if sv.ndim == 3:
            sv = sv[0]
        importance = np.abs(sv).mean(axis=0)
        method = "mean_abs_shap"
    except Exception as exc:  # noqa: BLE001 - keep the pipeline reproducible
        print(f"SHAP failed ({exc}); using LightGBM gain importance.")
        importance = final.feature_importances_.astype(float)
        method = "gain"

    imp_df = pd.DataFrame({"feature": full_features, "importance": importance, "method": method})
    imp_df = imp_df.sort_values("importance", ascending=False).reset_index(drop=True)
    imp_df["rank"] = np.arange(1, len(imp_df) + 1)
    imp_df.to_csv(OUT / "m1_feature_importance.csv", index=False, encoding="utf-8-sig")

    # Honest, out-of-fold R1 table.
    r1 = df[["douar_code", "commune_code", "commune_fr", "confidence", "lat", "lon", TARGET]].copy()
    r1 = r1.rename(columns={TARGET: "y_true_winter_health_min"})
    r1["m1_pred_cv"] = full["pred"]
    r1["m1_q10_cv"] = full["q10_cal"]
    r1["m1_q90_cv"] = full["q90_cal"]
    r1["m1_residual"] = r1["m1_pred_cv"] - r1["y_true_winter_health_min"]
    r1["m1_interval_width"] = r1["m1_q90_cv"] - r1["m1_q10_cv"]
    r1.to_parquet(INTERIM_DIR / "r1_m1_chefchaouen.parquet", index=False)
    r1.to_csv(OUT / "m1_predictions.csv", index=False, encoding="utf-8-sig")

    # Plot: predicted vs actual, residuals, top features.
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    axes[0].scatter(y, full["pred"], s=12, alpha=0.5, color="#2563EB")
    lim = [0, max(float(np.nanmax(y)), float(np.nanmax(full["pred"]))) * 1.05]
    axes[0].plot(lim, lim, "--", color="#111827", linewidth=1)
    axes[0].set_xlim(lim); axes[0].set_ylim(lim)
    axes[0].set_xlabel("GIS winter health time (min)")
    axes[0].set_ylabel("M1 out-of-fold prediction (min)")
    axes[0].set_title("M1 vs GIS — spatial CV")
    axes[0].grid(alpha=0.2)

    axes[1].hist(full["pred"] - y, bins=40, color="#D97706", alpha=0.8)
    axes[1].axvline(0, color="#111827", linewidth=1)
    axes[1].set_xlabel("Prediction − GIS (min)")
    axes[1].set_ylabel("Douars")
    axes[1].set_title("Residuals")

    top = imp_df.head(15).iloc[::-1]
    axes[2].barh(top["feature"], top["importance"], color="#059669")
    axes[2].set_xlabel("Mean |SHAP| (min)" if method == "mean_abs_shap" else "Gain")
    axes[2].set_title("What drives the estimate")
    axes[2].tick_params(axis="y", labelsize=8)
    plt.tight_layout()
    fig.savefig(MAPS / "m1_validation.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Metrics JSON and features list.
    payload = {
        "target": TARGET,
        "n": int(len(df)),
        "spatial_cv": "GroupKFold by commune, 5 folds",
        "models": {r["model"]: {k: v for k, v in r.items() if k != "model"} for r in rows},
        "intervals": {
            "raw_quantile_coverage_80": full["coverage_80"],
            "raw_quantile_width_min": full["mean_interval_width"],
            "calibrated_coverage_80": full["coverage_80_cal"],
            "calibrated_width_min": full["mean_interval_width_cal"],
        },
        "feature_importance_method": method,
        "features": {
            "full": full_features,
            "strict_no_osm_road": strict_features,
        },
    }
    (MODEL_DIR / "metrics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (MODEL_DIR / "features.json").write_text(
        json.dumps({"full": full_features, "strict": strict_features}, indent=2), encoding="utf-8"
    )

    # Model card.
    card = f"""# M1 — Village access model (Chefchaouen pilot)

**Purpose.** Estimate winter travel time to the nearest health centre where the
GIS access engine cannot run, and quantify the uncertainty. This is a
**surrogate** for the GIS, not a source of truth.

**Target.** `{TARGET}` — computed by the access engine (Stage 05).

**Data.** {len(df)} Chefchaouen douars. {int((df['confidence']=='high').sum())} high-confidence,
{int((df['confidence']=='medium').sum())} medium, {int((df['confidence']=='low').sum())} low.
20.7% of the HCP socio-economic and road-distance fields are missing (small douars).

**Features.** Terrain, population/vulnerability, HCP road access, OSM road
distances, spatial context, and geolocation confidence. Direct service
distances (`dist_health_centre_km`, school/college distances) and all GIS
access-time columns are excluded.

**Validation.** GroupKFold by commune, 5 folds. Random KFold is reported only as
a contrast to expose spatial leakage.

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | {full['baseline_metrics']['mae']:.1f} | {full['baseline_metrics']['rmse']:.1f} | {full['baseline_metrics']['medae']:.1f} | {full['baseline_metrics']['r2']:.2f} | {full['baseline_metrics']['spearman']:.2f} | {full['baseline_metrics']['bias']:.1f} |
| Full, spatial CV | {full['metrics']['mae']:.1f} | {full['metrics']['rmse']:.1f} | {full['metrics']['medae']:.1f} | {full['metrics']['r2']:.2f} | {full['metrics']['spearman']:.2f} | {full['metrics']['bias']:.1f} |
| Strict, spatial CV | {strict['metrics']['mae']:.1f} | {strict['metrics']['rmse']:.1f} | {strict['metrics']['medae']:.1f} | {strict['metrics']['r2']:.2f} | {strict['metrics']['spearman']:.2f} | {strict['metrics']['bias']:.1f} |
| Full, random CV | {random_cv['metrics']['mae']:.1f} | {random_cv['metrics']['rmse']:.1f} | {random_cv['metrics']['medae']:.1f} | {random_cv['metrics']['r2']:.2f} | {random_cv['metrics']['spearman']:.2f} | {random_cv['metrics']['bias']:.1f} |

**80% interval.** Raw quantile models cover {full['coverage_80']*100:.0f}% (mean width
{full['mean_interval_width']:.1f} min). After calibration on out-of-fold residuals,
coverage is {full['coverage_80_cal']*100:.0f}% (mean width
{full['mean_interval_width_cal']:.1f} min). The calibrated interval is the one used in R1.

**Limitations.** The target is the GIS estimate, not a field observation. The
model inherits the 26.8% low-confidence geolocation and the missing HCP fields.
Land cover is uniform in the pilot cost surface. No field validation yet.

**Use.** Fill gaps and flag uncertainty; do not overwrite the GIS result. The
dashboard should show the interval, not only the point estimate.
"""
    (MODEL_DIR / "CARD.md").write_text(card, encoding="utf-8")

    print(metrics_df.to_string(index=False))
    print(f"\n80% raw quantile coverage: {full['coverage_80']*100:.1f}%")
    print(f"80% calibrated coverage: {full['coverage_80_cal']*100:.1f}%")
    print(f"calibrated width: {full['mean_interval_width_cal']:.1f} min")
    print("\nTop features:")
    print(imp_df.head(12).to_string(index=False))
    print(f"\nwrote {MODEL_DIR / 'CARD.md'}")
    print(f"wrote {OUT / 'm1_cv_metrics.csv'}")


if __name__ == "__main__":
    main()
