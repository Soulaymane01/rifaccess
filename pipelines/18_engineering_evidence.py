#!/usr/bin/env python3
"""Stage 18 — engineering evidence for model and algorithm choices in a province.

Produces the comparison tables used by:
- notebooks/01_m1_model_selection.ipynb
- notebooks/02_m2_model_selection.ipynb
- notebooks/03_decision_algorithms.ipynb

Outputs
-------
output/tables/model_selection_m1.csv
output/tables/model_selection_m2_health.csv
output/tables/model_selection_m2_school.csv
output/tables/decision_algorithms_8m_60.csv
output/tables/engineering_evidence_summary.json
output/maps/engineering_model_selection.png
output/maps/engineering_decision_algorithms.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR  # noqa: E402
from rifaccess.experiments import (  # noqa: E402
    build_decision_data,
    compare_decision_algorithms,
    compare_m1_models,
    compare_m2_models,
)
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

TABLES = OUTPUT_DIR / "tables"
MAPS = OUTPUT_DIR / "maps"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    TABLES.mkdir(parents=True, exist_ok=True)
    MAPS.mkdir(parents=True, exist_ok=True)

    # M1 — regression model family comparison on the production features.
    m1 = pd.read_parquet(INTERIM_DIR / f"features_{slug}.parquet")
    m1["douar_code"] = normalize_douar_code(m1["douar_code"])
    m1["commune_code"] = m1["commune_code"].astype(str)
    m1_table = compare_m1_models(m1)
    m1_name = scoped_name("model_selection_m1", slug)
    m1_table.to_csv(TABLES / f"{m1_name}.csv", index=False, encoding="utf-8-sig")

    # M2 — presence classifiers on the actual training samples exported by 10/14.
    health_training = INTERIM_DIR / f"{scoped_name('m2_health_training', slug)}.parquet"
    school_training = INTERIM_DIR / f"{scoped_name('m2_school_training', slug)}.parquet"
    m2_health = compare_m2_models(pd.read_parquet(health_training))
    m2_health_name = scoped_name("model_selection_m2_health", slug)
    m2_health.to_csv(TABLES / f"{m2_health_name}.csv", index=False, encoding="utf-8-sig")
    if school_training.exists():
        m2_school = compare_m2_models(pd.read_parquet(school_training))
        m2_school_name = scoped_name("model_selection_m2_school", slug)
        m2_school.to_csv(TABLES / f"{m2_school_name}.csv", index=False, encoding="utf-8-sig")
        school_skipped = None
    else:
        m2_school = pd.DataFrame(columns=["model", "AUC", "AP", "Brier", "accuracy@0.5"])
        school_skipped = (
            f"{province}: school M2 training is unavailable because HCP 7-12 demand "
            "could not be allocated (missing share_under_15)."
        )
        print(f"WARNING: {school_skipped}")

    # Decision algorithms — same 8M/60 health scenario for all rows.
    data = build_decision_data(
        threshold=60, budget=8_000_000, cost_per_site=4_000_000, province=province
    )
    algorithms = compare_decision_algorithms(data)
    decision_name = scoped_name("decision_algorithms_8m_60", slug)
    algorithms.to_csv(TABLES / f"{decision_name}.csv", index=False, encoding="utf-8-sig")

    summary = {
        "m1": {
            "best_mae": m1_table.iloc[0]["model"],
            "best_mae_value": round(float(m1_table.iloc[0]["MAE"]), 3),
            "best_rank": m1_table.sort_values("Spearman", ascending=False).iloc[0]["model"],
            "note": (
                "Ridge(alpha=1.0) is compared with LightGBM, random forest and "
                "HistGradientBoosting under GroupKFold by commune. R1 is a "
                "ranking/prioritisation layer, so MAE and rank stability are the "
                "decision-relevant metrics."
            ),
        },
        "m2_health": {
            "best_auc": m2_health.iloc[0]["model"],
            "best_auc_value": round(float(m2_health.iloc[0]["AUC"]), 3),
            "best_ap_value": round(float(m2_health.iloc[0]["AP"]), 3),
        },
        "m2_school": (
            {
                "best_auc": m2_school.iloc[0]["model"],
                "best_auc_value": round(float(m2_school.iloc[0]["AUC"]), 3),
                "note": (
                    "Random forest is marginally better on school AUC/AP/Brier. LightGBM is "
                    "within 0.008 AUC and 0.007 AP, and is retained for one model family, "
                    "native NaN handling, quantile support and TreeSHAP."
                ),
            }
            if not m2_school.empty
            else {"skipped": True, "reason": school_skipped}
        ),
        "decision": {
            "scenario": "8M MAD, 60 min, 4M MAD per site",
            "best_coverage": algorithms.sort_values("people_reached", ascending=False).iloc[0]["algorithm"],
            "note": (
                "MCLP guarantees the optimum under budget, commune and equity constraints. "
                "Greedy max coverage coincides here at k=2, but has no optimality guarantee "
                "and cannot encode the equity floor. p-median optimises mean time, not the "
                "60-min coverage threshold. M2 top-k is not a decision algorithm."
            ),
        },
    }
    summary_name = scoped_name("engineering_evidence_summary", slug)
    (TABLES / f"{summary_name}.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    # Figure 1: model selection.
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    x = np.arange(len(m1_table))
    axes[0].bar(x, m1_table["MAE"], color="#2563eb")
    axes[0].set_xticks(x, m1_table["model"], rotation=25, ha="right", fontsize=8)
    axes[0].set_ylabel("MAE (min)")
    axes[0].set_title("M1 — spatial CV MAE (lower is better)")
    axes[0].grid(axis="y", alpha=0.2)

    for ax, table, title in [
        (axes[1], m2_health, "M2 health — AUC / AP"),
        (axes[2], m2_school, "M2 school — AUC / AP"),
    ]:
        if table.empty:
            ax.text(
                0.5, 0.5, "Données indisponibles\n(pas d'imputation)",
                ha="center", va="center", transform=ax.transAxes, fontsize=10,
            )
            ax.set_xticks([]); ax.set_yticks([])
            ax.set_title(title)
            continue
        order = table.sort_values("AUC", ascending=True)
        yy = np.arange(len(order))
        ax.barh(yy - 0.18, order["AUC"], height=0.35, color="#0f766e", label="AUC")
        ax.barh(yy + 0.18, order["AP"], height=0.35, color="#f59e0b", label="AP")
        ax.set_yticks(yy, order["model"], fontsize=8)
        ax.set_xlim(0, 1)
        ax.set_title(title)
        ax.legend(fontsize=8)
        ax.grid(axis="x", alpha=0.2)
    plt.tight_layout()
    fig.savefig(MAPS / f"{scoped_name('engineering_model_selection', slug)}.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Figure 2: decision algorithms — coverage vs equity.
    fig, ax = plt.subplots(figsize=(10, 6))
    for _, row in algorithms.iterrows():
        ax.scatter(
            row["coverage_gain_pp"], row["equity_newly_covered"],
            s=80, label=row["algorithm"],
        )
        ax.annotate(
            row["algorithm"], (row["coverage_gain_pp"], row["equity_newly_covered"]),
            xytext=(5, 5), textcoords="offset points", fontsize=8,
        )
    ax.set_xlabel("Coverage gain (pp)")
    ax.set_ylabel("Equity-group people newly covered")
    ax.set_title("8M MAD / 60 min — decision algorithms")
    ax.grid(alpha=0.25)
    plt.tight_layout()
    fig.savefig(MAPS / f"{scoped_name('engineering_decision_algorithms', slug)}.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    print("M1 model selection")
    print(m1_table.round(3).to_string(index=False))
    print("\nM2 health")
    print(m2_health.round(3).to_string(index=False))
    print("\nM2 school")
    print(m2_school.round(3).to_string(index=False))
    print("\nDecision algorithms — 8M/60")
    print(algorithms[[
        "algorithm", "sites", "selected_communes", "coverage_gain_pp",
        "people_reached", "equity_newly_covered", "mean_time_after_min",
    ]].round(2).to_string(index=False))
    print(f"\nwrote {TABLES / f'{summary_name}.json'}")


if __name__ == "__main__":
    main()
