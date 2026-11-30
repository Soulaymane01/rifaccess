#!/usr/bin/env python3
"""Stage 07 — M1 baseline for a province (TTH scale-up).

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
output/tables/m1_cv_metrics[_<slug>].csv
output/tables/m1_feature_importance[_<slug>].csv
output/tables/m1_predictions[_<slug>].csv
output/maps/m1_validation[_<slug>].png
models/m1_village_access[_<slug>]/{model.txt,features.json,metrics.json,CARD.md}
data/interim/r1_m1_<slug>.parquet

Usage
-----
python pipelines/07_m1.py --province Chefchaouen
python pipelines/07_m1.py --province "Al Hoceima"
python pipelines/07_m1.py --pooled          # all 8 TTH provinces, 1,939 located douars
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score
from sklearn.model_selection import GroupKFold, KFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, MODELS_DIR, OUTPUT_DIR  # noqa: E402
from rifaccess.scaling import TTH_PROVINCES, province_slug, scoped_name  # noqa: E402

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
    "confidence_score", "conf_high", "conf_medium",
    "geo_osm_exact_ar", "geo_osm_fraction_ar",
    "geo_osm_fuzzy_ar", "geo_osm_substring_ar",
    "geo_hcp_official_xy",
]


def metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    rank = float("nan")
    if len(y) > 2 and np.std(y) > 0 and np.std(pred) > 0:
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


def make_model() -> object:
    """Production M1: median imputation + scaling + Ridge.

    Ridge won the honest spatial CV on the Chefchaouen pilot and remains the
    production surrogate. LightGBM is retained as a nonlinear benchmark in the
    model-selection notebook; it is not used for the production point estimate
    or interval.
    """
    return make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        Ridge(alpha=1.0),
    )


def cv_predictions(df: pd.DataFrame, features: list[str], splitter, groups=None) -> dict:
    """Return out-of-fold predictions, conformal residual interval and fold metrics."""
    X = df[features]
    y = df[TARGET].to_numpy()
    n = len(df)
    pred = np.full(n, np.nan)
    baseline = np.full(n, np.nan)
    fold_metrics = []

    split_iter = splitter.split(X, y, groups) if groups is not None else splitter.split(X, y)
    for train_idx, test_idx in split_iter:
        y_train = y[train_idx]
        model = make_model()
        model.fit(X.iloc[train_idx], y_train)
        pred[test_idx] = model.predict(X.iloc[test_idx])
        baseline[test_idx] = float(np.median(y_train))
        fold_metrics.append(metrics(y[test_idx], pred[test_idx]))

    # Conformal-style 80% interval from out-of-fold residuals. The same residual
    # quantiles are used for every fold; the final coverage is reported honestly.
    q10_res, q90_res = np.quantile(y - pred, [0.10, 0.90])
    q10 = pred + q10_res
    q90 = pred + q90_res
    return {
        "pred": pred, "q10": q10, "q90": q90, "baseline": baseline,
        "metrics": metrics(y, pred), "baseline_metrics": metrics(y, baseline),
        "fold_metrics": fold_metrics,
        "coverage_80": float(np.mean((y >= q10) & (y <= q90))),
        "mean_interval_width": float(np.mean(q90 - q10)),
    }


def _ensure_dummy_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add the fixed confidence/geolocation dummy schema when a pilot file predates it."""
    out = df.copy()
    dummies = [
        "conf_high", "conf_medium",
        "geo_unlocated", "geo_osm_exact_ar", "geo_osm_fraction_ar",
        "geo_osm_fuzzy_ar", "geo_osm_substring_ar", "geo_hcp_official_xy",
    ]
    for col in dummies:
        if col not in out.columns:
            out[col] = 0
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    ap.add_argument(
        "--pooled",
        action="store_true",
        help="Train one model on all 8 TTH provinces (overrides --province).",
    )
    args = ap.parse_args()
    pooled = args.pooled or args.province.upper() == "TTH"
    province = "TTH" if pooled else args.province
    province_label = "TTH (8 provinces)" if pooled else province
    slug = "tth" if pooled else province_slug(province)

    OUT = OUTPUT_DIR / "tables"
    MAPS = OUTPUT_DIR / "maps"
    MODEL_DIR = MODELS_DIR / scoped_name("m1_village_access", slug)
    OUT.mkdir(parents=True, exist_ok=True)
    MAPS.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    # Per-province frames are kept for the pooled model so per-province R1
    # tables can be exported without overwriting the Chefchaouen pilot.
    frames: dict[str, pd.DataFrame] = {}
    if pooled:
        provinces = TTH_PROVINCES
        for name in provinces:
            frame = pd.read_parquet(INTERIM_DIR / f"features_{province_slug(name)}.parquet")
            frame["douar_code"] = normalize_douar_code(frame["douar_code"])
            frame["commune_code"] = frame["commune_code"].astype(str)
            frame["province_fr"] = frame["province_fr"].astype(str)
            frames[name] = _ensure_dummy_columns(frame)
        features_all = pd.concat(frames.values(), ignore_index=True)
    else:
        frame = pd.read_parquet(INTERIM_DIR / f"features_{slug}.parquet")
        frame["douar_code"] = normalize_douar_code(frame["douar_code"])
        frame["commune_code"] = frame["commune_code"].astype(str)
        frame["province_fr"] = frame["province_fr"].astype(str)
        frames[province] = _ensure_dummy_columns(frame)
        features_all = frames[province]

    n_total = len(features_all)
    n_unlocated = int(features_all[TARGET].isna().sum())
    df = features_all[features_all[TARGET].notna()].reset_index(drop=True)
    y = df[TARGET].to_numpy()

    full_features = TERRAIN + POPULATION + ROAD_HCP + ROAD_OSM + CONTEXT + CONFIDENCE
    strict_features = TERRAIN + POPULATION + ROAD_HCP + CONTEXT + CONFIDENCE
    missing = [c for c in full_features if c not in df.columns]
    if missing:
        raise KeyError(f"Missing features: {missing}")
    all_missing = [c for c in full_features if df[c].notna().sum() == 0]
    if all_missing:
        print(f"WARNING: dropping all-missing features for {province_label}: {all_missing}")
        full_features = [c for c in full_features if c not in all_missing]
        strict_features = [c for c in strict_features if c not in all_missing]

    groups = df["commune_code"].to_numpy()
    n_groups = int(df["commune_code"].nunique())
    if n_groups < 2:
        raise ValueError(f"{province_label} has only {n_groups} commune group(s); GroupKFold needs at least 2")
    # Small provinces cannot support 5 spatial folds. The pooled model has
    # 119 commune groups; per-province M'diq-Fnideq has only 2.
    n_splits = min(5, n_groups)
    gkf = GroupKFold(n_splits=n_splits)
    full = cv_predictions(df, full_features, gkf, groups)
    strict = cv_predictions(df, strict_features, gkf, groups)

    # The interval is the empirical 10–90% residual band. It is calibrated by
    # construction on out-of-fold residuals; no separate quantile model is used.
    resid = y - full["pred"]
    q10_res, q90_res = np.quantile(resid, [0.10, 0.90])
    full["q10_cal"] = full["pred"] + q10_res
    full["q90_cal"] = full["pred"] + q90_res
    full["coverage_80_cal"] = float(np.mean((y >= full["q10_cal"]) & (y <= full["q90_cal"])))
    full["mean_interval_width_cal"] = float(np.mean(full["q90_cal"] - full["q10_cal"]))

    # Random CV is only a contrast: it leaks neighbouring douars.
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)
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
    metrics_name = scoped_name("m1_cv_metrics", slug)
    metrics_df.to_csv(OUT / f"{metrics_name}.csv", index=False, encoding="utf-8-sig")

    # Per-province out-of-fold metrics for the same model. This is the honest
    # way to show where the pooled surrogate transfers well (or does not).
    per_rows = []
    for name in frames:
        mask = (df["province_fr"] == name).to_numpy()
        if not mask.any():
            continue
        per_rows.append({"province": name, "n": int(mask.sum()), **metrics(y[mask], full["pred"][mask])})
    per_prov_df = pd.DataFrame(per_rows)
    per_prov_name = scoped_name("m1_cv_metrics_by_province", slug)
    per_prov_df.to_csv(OUT / f"{per_prov_name}.csv", index=False, encoding="utf-8-sig")

    # Final model on all data, for deployment and coefficient interpretation.
    final = make_model()
    final.fit(df[full_features], df[TARGET])
    joblib.dump(final, MODEL_DIR / "model.joblib")

    # Ridge coefficients are on standardized features (after median imputation).
    importance = np.abs(final.named_steps["ridge"].coef_.astype(float))
    method = "abs_standardized_coefficient"

    imp_df = pd.DataFrame({"feature": full_features, "importance": importance, "method": method})
    imp_df = imp_df.sort_values("importance", ascending=False).reset_index(drop=True)
    imp_df["rank"] = np.arange(1, len(imp_df) + 1)
    (MODEL_DIR / "model.txt").write_text(
        "# M1 production model — Ridge(alpha=1.0) after median imputation and scaling\n"
        "# Coefficients are on standardized features; positive = longer estimated time.\n"
        + "\n".join(
            f"{row.feature}\t{coef:+.6f}"
            for row, coef in zip(
                imp_df.itertuples(index=False),
                final.named_steps["ridge"].coef_[imp_df.index],
            )
        )
        + "\n",
        encoding="utf-8",
    )
    imp_name = scoped_name("m1_feature_importance", slug)
    imp_df.to_csv(OUT / f"{imp_name}.csv", index=False, encoding="utf-8-sig")

    # Honest, out-of-fold R1 table. Unlocated douars are kept as rows with
    # blank predictions, never dropped and never filled.
    r1 = features_all[
        ["douar_code", "commune_code", "commune_fr", "province_fr", "confidence", "lat", "lon", TARGET]
    ].copy()
    r1 = r1.rename(columns={TARGET: "y_true_winter_health_min"})
    pred_map = pd.Series(full["pred"], index=df["douar_code"])
    q10_map = pd.Series(full["q10_cal"], index=df["douar_code"])
    q90_map = pd.Series(full["q90_cal"], index=df["douar_code"])
    r1["m1_pred_cv"] = r1["douar_code"].map(pred_map)
    r1["m1_q10_cv"] = r1["douar_code"].map(q10_map)
    r1["m1_q90_cv"] = r1["douar_code"].map(q90_map)
    r1["m1_residual"] = r1["m1_pred_cv"] - r1["y_true_winter_health_min"]
    r1["m1_interval_width"] = r1["m1_q90_cv"] - r1["m1_q10_cv"]

    r1.to_parquet(INTERIM_DIR / f"r1_m1_{slug}.parquet", index=False)
    pred_name = scoped_name("m1_predictions", slug)
    r1.to_csv(OUT / f"{pred_name}.csv", index=False, encoding="utf-8-sig")

    if pooled:
        # Do not overwrite the Chefchaouen pilot R1. The seven new provinces
        # receive pooled out-of-fold predictions for Stage 08 and Phase C.
        for name in frames:
            name_slug = province_slug(name)
            if name_slug == "chefchaouen":
                continue
            sub = r1[r1["province_fr"] == name].copy()
            sub.to_parquet(INTERIM_DIR / f"r1_m1_{name_slug}.parquet", index=False)
            sub.to_csv(OUT / f"m1_predictions_{name_slug}.csv", index=False, encoding="utf-8-sig")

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
    axes[2].set_xlabel("|Standardized coefficient|")
    axes[2].set_title("What drives the estimate")
    axes[2].tick_params(axis="y", labelsize=8)
    plt.tight_layout()
    map_name = scoped_name("m1_validation", slug)
    fig.savefig(MAPS / f"{map_name}.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Metrics JSON and features list.
    payload = {
        "target": TARGET,
        "scope": "pooled_tth" if pooled else "province",
        "province": province_label,
        "provinces": list(frames) if pooled else [province],
        "n": int(len(df)),
        "n_total": n_total,
        "n_unlocated": n_unlocated,
        "n_commune_groups": n_groups,
        "spatial_cv": f"GroupKFold by commune, {n_splits} folds",
        "models": {r["model"]: {k: v for k, v in r.items() if k != "model"} for r in rows},
        "per_province": per_prov_df.to_dict(orient="records"),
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
    hcp_cols = [
        c for c in ["share_under_15", "share_60_plus", "pop_15_plus",
                    "dist_paved_road_km", "dist_carrossable_road_km"]
        if c in df.columns
    ]
    hcp_missing_pct = float(df[hcp_cols].isna().any(axis=1).mean() * 100.0)
    coverage_caveat = ""
    if pooled or slug == "ouezzane":
        coverage_caveat = (
            "\n**Coverage caveat.** Only 20 / 509 douars in Ouezzane have "
            "coordinates (3.9%); 489 douars remain unlocated and are excluded "
            "from training. The pooled model is not a substitute for field "
            "data in Ouezzane.\n"
        )
    per_table = ""
    if len(per_prov_df) > 0:
        per_table = (
            "\n**Per-province out-of-fold metrics (same model).**\n\n"
            "| Province | n | MAE (min) | R² | Spearman |\n"
            "|---|---:|---:|---:|---:|\n"
            + "\n".join(
                f"| {row.province} | {int(row.n)} | {row.mae:.1f} | {row.r2:.2f} | {row.spearman:.2f} |"
                for row in per_prov_df.itertuples(index=False)
            )
            + "\n"
        )

    card = f"""# M1 — Village access model ({province_label})

**Purpose.** Estimate winter travel time to the nearest health centre where the
GIS access engine cannot run, and quantify the uncertainty. This is a
**surrogate** for the GIS, not a source of truth.

**Target.** `{TARGET}` — computed by the access engine (Stage 05).

**Scope.** {'One pooled model across the 8 TTH provinces.' if pooled else 'One model for this province.'}
The pooled model is trained on {len(df)} located douars from {n_total} total
douars; {n_unlocated} unlocated douars are excluded because their access target
is not defined. {int((df['confidence']=='high').sum())} high-confidence,
{int((df['confidence']=='medium').sum())} medium.
{hcp_missing_pct:.1f}% of the HCP socio-economic and road-distance fields are missing (small douars).{coverage_caveat}

**Features.** Terrain, population/vulnerability, HCP road access, OSM road
distances, spatial context, and geolocation confidence. Direct service
distances (`dist_health_centre_km`, school/college distances) and all GIS
access-time columns are excluded. Coefficients are saved in `model.txt`; the
deployable pipeline is `model.joblib`.

**Model.** Ridge(alpha=1.0) on median-imputed, standardized features. Ridge won
the honest spatial CV on the Chefchaouen pilot and remains the production
surrogate. LightGBM, random forest and HistGradientBoosting are reported as
benchmarks in the model-selection notebook.

**Validation.** GroupKFold by commune, {n_splits} folds over {n_groups} commune
groups. Random KFold is reported only as a contrast to expose spatial leakage.

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | {full['baseline_metrics']['mae']:.1f} | {full['baseline_metrics']['rmse']:.1f} | {full['baseline_metrics']['medae']:.1f} | {full['baseline_metrics']['r2']:.2f} | {full['baseline_metrics']['spearman']:.2f} | {full['baseline_metrics']['bias']:.1f} |
| Full, spatial CV | {full['metrics']['mae']:.1f} | {full['metrics']['rmse']:.1f} | {full['metrics']['medae']:.1f} | {full['metrics']['r2']:.2f} | {full['metrics']['spearman']:.2f} | {full['metrics']['bias']:.1f} |
| Strict, spatial CV | {strict['metrics']['mae']:.1f} | {strict['metrics']['rmse']:.1f} | {strict['metrics']['medae']:.1f} | {strict['metrics']['r2']:.2f} | {strict['metrics']['spearman']:.2f} | {strict['metrics']['bias']:.1f} |
| Full, random CV | {random_cv['metrics']['mae']:.1f} | {random_cv['metrics']['rmse']:.1f} | {random_cv['metrics']['medae']:.1f} | {random_cv['metrics']['r2']:.2f} | {random_cv['metrics']['spearman']:.2f} | {random_cv['metrics']['bias']:.1f} |
{per_table}
**80% interval.** The empirical 10–90% residual band covers
{full['coverage_80_cal']*100:.0f}% of out-of-fold observations (mean width
{full['mean_interval_width_cal']:.1f} min). It is the interval used in R1.

**Limitations.** The target is the GIS estimate, not a field observation. The
model inherits the missing HCP fields and geolocation uncertainty. Unlocated
douars are not modelled; they are reported separately in the handoff.
Land cover is uniform in the cost surface. No field validation yet.

**Use.** Fill gaps and flag uncertainty; do not overwrite the GIS result. The
dashboard should show the interval, not only the point estimate.
"""
    (MODEL_DIR / "CARD.md").write_text(card, encoding="utf-8")

    print(metrics_df.to_string(index=False))
    print(f"\n80% raw quantile coverage: {full['coverage_80']*100:.1f}%")
    print(f"80% calibrated coverage: {full['coverage_80_cal']*100:.1f}%")
    print(f"calibrated width: {full['mean_interval_width_cal']:.1f} min")
    if len(per_prov_df) > 1:
        print("\nPer-province:")
        print(per_prov_df.round(2).to_string(index=False))
    print("\nTop features:")
    print(imp_df.head(12).to_string(index=False))
    print(f"\nwrote {MODEL_DIR / 'CARD.md'}")
    print(f"wrote {OUT / f'{metrics_name}.csv'}")


if __name__ == "__main__":
    main()
