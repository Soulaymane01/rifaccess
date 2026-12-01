#!/usr/bin/env python3
"""Stage 08 — desk validation of R1 and M1 for a province (TTH scale-up).

No field data. The checks are:
1. M1 error by confidence tier.
2. RAI / Isolation Gap by confidence tier.
3. Correlation between GIS times and the HCP distance columns.
4. Top-20 / top-50 rank stability with and without low-confidence douars.
5. Health-centre threshold sensitivity (45/60/75/90/120 min).
6. Equity: coverage by vulnerability quintile.
7. Outlier table for desktop review.

Outputs
-------
output/tables/desk_m1_by_confidence.csv
output/tables/desk_rai_by_confidence.csv
output/tables/desk_hcp_correlation.csv
output/tables/desk_rank_stability.csv
output/tables/desk_threshold_sensitivity.csv
output/tables/desk_equity.csv
output/tables/desk_outliers.csv
output/tables/desk_validation_summary.json
output/maps/desk_validation.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr
from sklearn.metrics import mean_absolute_error, mean_squared_error, median_absolute_error, r2_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

TARGET = "time_health_centre_winter_moderate_min"
CONFIDENCE = ["all", "high", "medium", "unlocated"]


def reg_metrics(df: pd.DataFrame) -> dict:
    valid = (
        df["y_true_winter_health_min"].notna()
        & df["m1_pred_cv"].notna()
        & df["m1_q10_cv"].notna()
        & df["m1_q90_cv"].notna()
    )
    sub = df.loc[valid]
    if sub.empty:
        return {
            "n": 0, "mae": np.nan, "rmse": np.nan, "medae": np.nan,
            "r2": np.nan, "spearman": np.nan, "bias": np.nan,
            "coverage_80": np.nan, "mean_interval_width": np.nan,
        }
    y = sub["y_true_winter_health_min"].to_numpy(dtype=float)
    p = sub["m1_pred_cv"].to_numpy(dtype=float)
    q10 = sub["m1_q10_cv"].to_numpy(dtype=float)
    q90 = sub["m1_q90_cv"].to_numpy(dtype=float)
    rank = float(spearmanr(y, p).statistic) if len(sub) > 2 and np.std(p) > 0 else np.nan
    return {
        "n": int(len(sub)),
        "mae": float(mean_absolute_error(y, p)),
        "rmse": float(np.sqrt(mean_squared_error(y, p))),
        "medae": float(median_absolute_error(y, p)),
        "r2": float(r2_score(y, p)),
        "spearman": rank,
        "bias": float(np.mean(p - y)),
        "coverage_80": float(np.mean((y >= q10) & (y <= q90))),
        "mean_interval_width": float(np.mean(q90 - q10)),
    }


def weighted_pct(df: pd.DataFrame, flag_col: str) -> float:
    valid = df[flag_col].notna()
    pop = df.loc[valid, "population"].to_numpy(dtype=float)
    if pop.sum() <= 0:
        return float("nan")
    return float(
        100.0 * np.sum(df.loc[valid, flag_col].to_numpy(dtype=float) * pop) / pop.sum()
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    TABLES = OUTPUT_DIR / "tables"
    MAPS = OUTPUT_DIR / "maps"
    TABLES.mkdir(parents=True, exist_ok=True)
    MAPS.mkdir(parents=True, exist_ok=True)

    feat = pd.read_parquet(INTERIM_DIR / f"features_{slug}.parquet")
    r1 = pd.read_parquet(INTERIM_DIR / f"r1_m1_{slug}.parquet")
    for df in (feat, r1):
        df["douar_code"] = normalize_douar_code(df["douar_code"])
    df = feat.merge(
        r1[["douar_code", "m1_pred_cv", "m1_q10_cv", "m1_q90_cv", "m1_residual"]],
        on="douar_code",
        how="left",
        validate="one_to_one",
    )
    df["confidence"] = df["confidence"].astype(str)
    y_col = "y_true_winter_health_min"
    df[y_col] = df[TARGET]

    # 1. M1 by confidence
    m1_rows = []
    for conf in CONFIDENCE:
        sub = df if conf == "all" else df[df["confidence"] == conf]
        metrics_row = reg_metrics(sub)
        if conf == "unlocated":
            metrics_row["n_total"] = len(sub)
            metrics_row["population_total"] = int(sub["population"].sum())
        if len(sub) == 0:
            continue
        m1_rows.append({"confidence": conf, **metrics_row})
    m1_df = pd.DataFrame(m1_rows)
    m1_df.to_csv(TABLES / f"{scoped_name('desk_m1_by_confidence', slug)}.csv", index=False, encoding="utf-8-sig")

    # 2. RAI by confidence
    rai_rows = []
    for conf in CONFIDENCE:
        sub = df if conf == "all" else df[df["confidence"] == conf]
        if len(sub) == 0:
            continue
        rai_rows.append({
            "confidence": conf,
            "n": len(sub),
            "population": int(sub["population"].sum()),
            "population_with_access": int(sub.loc[sub[TARGET].notna(), "population"].sum()),
            "rai_classic_pct": weighted_pct(sub, "rai_classic_flag"),
            "rai_time_summer_pct": weighted_pct(sub, "rai_time_summer_flag"),
            "rai_time_winter_pct": weighted_pct(sub, "rai_time_winter_moderate_flag"),
        })
    rai_df = pd.DataFrame(rai_rows)
    rai_df["gap_summer_pp"] = rai_df["rai_classic_pct"] - rai_df["rai_time_summer_pct"]
    rai_df["gap_winter_pp"] = rai_df["rai_classic_pct"] - rai_df["rai_time_winter_pct"]
    rai_df.to_csv(TABLES / f"{scoped_name('desk_rai_by_confidence', slug)}.csv", index=False, encoding="utf-8-sig")

    # 3. HCP distance correlation
    corr_rows = []
    pairs = [
        ("health_winter_time", "time_health_centre_winter_moderate_min", "dist_health_centre_km"),
        ("paved_road_winter_time", "time_road_winter_moderate_min", "dist_paved_road_km"),
        ("paved_road_summer_time", "time_road_summer_min", "dist_paved_road_km"),
    ]
    for label, tcol, hcol in pairs:
        if tcol not in df.columns or hcol not in df.columns:
            continue
        for conf in CONFIDENCE:
            sub = df if conf == "all" else df[df["confidence"] == conf]
            sub = sub[[tcol, hcol]].dropna()
            if len(sub) < 3:
                continue
            corr_rows.append({
                "pair": label, "confidence": conf, "n": len(sub),
                "spearman": float(spearmanr(sub[tcol], sub[hcol]).statistic),
                "pearson": float(pearsonr(sub[tcol], sub[hcol]).statistic),
            })
    corr_df = pd.DataFrame(corr_rows)
    corr_df.to_csv(TABLES / f"{scoped_name('desk_hcp_correlation', slug)}.csv", index=False, encoding="utf-8-sig")

    # 4. Rank stability
    def top_set(df_in, col, k):
        return set(df_in.nlargest(k, col)["douar_code"])

    high = df[df["confidence"] == "high"]
    stability = {
        "n_all": len(df),
        "n_unlocated": int((df["confidence"] == "unlocated").sum()),
        "n_high": len(high),
        "top20_isolation_all": sorted(top_set(df, "isolation_score_winter_moderate", 20)),
        "top20_isolation_high": sorted(top_set(high, "isolation_score_winter_moderate", 20)),
        "top20_overlap_isolation": len(
            top_set(df, "isolation_score_winter_moderate", 20)
            & top_set(high, "isolation_score_winter_moderate", 20)
        ),
        "top50_overlap_isolation": len(
            top_set(df, "isolation_score_winter_moderate", 50)
            & top_set(high, "isolation_score_winter_moderate", 50)
        ),
        "top20_overlap_m1": len(
            top_set(df, "m1_pred_cv", 20) & top_set(high, "m1_pred_cv", 20)
        ),
        "top50_overlap_m1": len(
            top_set(df, "m1_pred_cv", 50) & top_set(high, "m1_pred_cv", 50)
        ),
    }
    pd.DataFrame([stability]).to_csv(TABLES / f"{scoped_name('desk_rank_stability', slug)}.csv", index=False, encoding="utf-8-sig")

    # 5. Threshold sensitivity (health centre threshold only; located demand only)
    params = load_parameters()
    tau0 = params["thresholds_min"]
    weights = params["isolation"]["weights"]
    beta = float(params["isolation"]["beta_vulnerability"])
    tiers = ["road", "primary_school", "college", "health_centre", "hospital"]
    valid = df[df[TARGET].notna()].copy()
    vuln = valid["vulnerability_pct"].fillna(valid["vulnerability_pct"].median()).to_numpy(dtype=float)
    threshold_rows = []
    for health_tau in (45, 60, 75, 90, 120):
        score = np.zeros(len(valid), dtype=float)
        for tier in tiers:
            tau = health_tau if tier == "health_centre" else float(tau0[tier])
            t = valid[f"time_{tier}_winter_moderate_min"].to_numpy(dtype=float)
            deficit = np.clip((t - tau) / tau, 0.0, 1.0)
            score += float(weights[tier]) * deficit
        score = 100.0 * score * (1.0 + beta * vuln) / (1.0 + beta)
        flag = (score >= float(params["isolation"]["flag_threshold"])) | (
            valid["time_health_centre_winter_moderate_min"].to_numpy(dtype=float) > health_tau
        )
        threshold_rows.append({
            "health_threshold_min": health_tau,
            "pop_over_threshold": int(valid.loc[
                valid["time_health_centre_winter_moderate_min"] > health_tau, "population"
            ].sum()),
            "pct_over_threshold": float(
                100.0 * valid.loc[valid["time_health_centre_winter_moderate_min"] > health_tau, "population"].sum()
                / valid["population"].sum()
            ),
            "mean_isolation_score": float(score.mean()),
            "flagged_population": int(valid.loc[flag, "population"].sum()),
            "flagged_pct": float(100.0 * valid.loc[flag, "population"].sum() / valid["population"].sum()),
        })
    threshold_df = pd.DataFrame(threshold_rows)
    threshold_df.to_csv(TABLES / f"{scoped_name('desk_threshold_sensitivity', slug)}.csv", index=False, encoding="utf-8-sig")

    # 6. Equity by vulnerability quintile (located demand only).
    # Al Hoceima has no vulnerability_pct at all in the interim data. Do not
    # impute it: report the equity diagnostic as unavailable instead.
    eq = valid[valid["vulnerability_pct"].notna()].copy()
    equity_available = len(eq) >= 5 and eq["vulnerability_pct"].nunique() >= 5
    equity_columns = [
        "quintile", "n", "population", "mean_health_winter_min",
        "p90_health_winter_min", "coverage_60min_pct", "coverage_90min_pct",
        "isolated_pct",
    ]
    if equity_available:
        eq["vuln_quintile"] = pd.qcut(
            eq["vulnerability_pct"].rank(method="first"), 5,
            labels=["Q1 lowest", "Q2", "Q3", "Q4", "Q5 highest"],
        )
        equity_rows = []
        for q, sub in eq.groupby("vuln_quintile", observed=True):
            pop = sub["population"].sum()
            equity_rows.append({
                "quintile": str(q),
                "n": len(sub),
                "population": int(pop),
                "mean_health_winter_min": float(
                    np.average(sub["time_health_centre_winter_moderate_min"], weights=sub["population"])
                ),
                "p90_health_winter_min": float(sub["time_health_centre_winter_moderate_min"].quantile(0.9)),
                "coverage_60min_pct": float(100.0 * sub.loc[
                    sub["time_health_centre_winter_moderate_min"] <= 60, "population"
                ].sum() / pop),
                "coverage_90min_pct": float(100.0 * sub.loc[
                    sub["time_health_centre_winter_moderate_min"] <= 90, "population"
                ].sum() / pop),
                "isolated_pct": float(100.0 * sub.loc[sub["isolated_flag_winter_moderate"] == 1, "population"].sum() / pop),
            })
        equity_df = pd.DataFrame(equity_rows)
    else:
        print("WARNING: vulnerability_pct is unavailable for equity quintiles; writing an empty table")
        equity_df = pd.DataFrame(columns=equity_columns)
    equity_df.to_csv(TABLES / f"{scoped_name('desk_equity', slug)}.csv", index=False, encoding="utf-8-sig")

    # 7. Outliers for desktop review
    out_cols = [
        "douar_code", "commune_fr", "confidence", "population",
        "y_true_winter_health_min", "m1_pred_cv", "m1_residual",
        "m1_q10_cv", "m1_q90_cv", "dist_health_centre_km", "isolation_score_winter_moderate",
    ]
    out = valid[out_cols].copy()
    pos = out.nlargest(20, "m1_residual").assign(direction="underestimated_by_m1")
    neg = out.nsmallest(20, "m1_residual").assign(direction="overestimated_by_m1")
    outliers = pd.concat([pos, neg], ignore_index=True)
    outliers.to_csv(TABLES / f"{scoped_name('desk_outliers', slug)}.csv", index=False, encoding="utf-8-sig")

    # Plot
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    ax = axes[0, 0]
    colors = {"all": "#111827", "high": "#059669", "medium": "#D97706", "unlocated": "#DC2626"}
    ax.bar(m1_df["confidence"], m1_df["mae"], color=[colors[c] for c in m1_df["confidence"]])
    ax.set_ylabel("MAE (min)")
    ax.set_title("M1 error by confidence tier")
    ax.grid(axis="y", alpha=0.2)

    ax = axes[0, 1]
    x = np.arange(len(rai_df))
    w = 0.26
    ax.bar(x - w, rai_df["rai_classic_pct"], w, label="Classic RAI", color="#64748B")
    ax.bar(x, rai_df["rai_time_summer_pct"], w, label="Time RAI summer", color="#2563EB")
    ax.bar(x + w, rai_df["rai_time_winter_pct"], w, label="Time RAI winter", color="#1E40AF")
    ax.set_xticks(x); ax.set_xticklabels(rai_df["confidence"])
    ax.set_ylabel("% of population")
    ax.set_title("Classic vs time-based access")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.2)

    ax = axes[1, 0]
    ax.plot(threshold_df["health_threshold_min"], threshold_df["pct_over_threshold"], marker="o", color="#D97706")
    ax.set_xlabel("Health-centre threshold (min)")
    ax.set_ylabel("% of population beyond")
    ax.set_title("Threshold sensitivity")
    ax.grid(alpha=0.2)

    ax = axes[1, 1]
    if equity_available:
        ax.bar(equity_df["quintile"], equity_df["coverage_60min_pct"], color="#059669")
        ax.set_ylabel("% covered within 60 min")
        ax.set_title("Coverage by vulnerability quintile")
        ax.tick_params(axis="x", labelrotation=20)
        ax.grid(axis="y", alpha=0.2)
    else:
        ax.text(
            0.5, 0.5, "Vulnérabilité indisponible\n(pas d'imputation)",
            ha="center", va="center", transform=ax.transAxes, fontsize=11,
        )
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title("Coverage by vulnerability quintile")

    fig.suptitle(f"{province} — desk validation", fontsize=14, weight="bold")
    plt.tight_layout()
    map_name = scoped_name("desk_validation", slug)
    fig.savefig(MAPS / f"{map_name}.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "n_total": int(len(df)),
        "n_unlocated": int((df["confidence"] == "unlocated").sum()),
        "population_total": int(df["population"].sum()),
        "population_unlocated": int(df.loc[df["confidence"] == "unlocated", "population"].sum()),
        "m1_by_confidence": m1_df.to_dict(orient="records"),
        "rai_by_confidence": rai_df.to_dict(orient="records"),
        "rank_stability": stability,
        "threshold_sensitivity": threshold_df.to_dict(orient="records"),
        "equity": equity_df.to_dict(orient="records"),
        "outliers_top": outliers.head(5)[out_cols].to_dict(orient="records"),
    }
    summary_name = scoped_name("desk_validation_summary", slug)
    (TABLES / f"{summary_name}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("=== M1 by confidence ===")
    print(m1_df.round(3).to_string(index=False))
    print("\n=== RAI by confidence ===")
    print(rai_df.round(1).to_string(index=False))
    print("\n=== HCP correlation ===")
    print(corr_df.round(3).to_string(index=False))
    print("\n=== Rank stability ===")
    print(json.dumps(stability, indent=2))
    print("\n=== Threshold sensitivity ===")
    print(threshold_df.round(1).to_string(index=False))
    print("\n=== Equity ===")
    print(equity_df.round(1).to_string(index=False))
    print(f"\nwrote {TABLES / f'{summary_name}.json'}")
    print(f"wrote {MAPS / f'{map_name}.png'}")


if __name__ == "__main__":
    main()
