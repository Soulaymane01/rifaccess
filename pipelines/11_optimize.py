#!/usr/bin/env python3
"""Stage 11 — constrained facility placement (R2).

This script chooses a portfolio of candidate sites under a budget and equity
constraint. It requires a **site × douar travel-time matrix** produced from the
Stage 05 road graph:

    data/interim/chefchaouen_site_douar_times.parquet
    columns: site_id, douar_code, time_winter_min[, time_summer_min]

If the matrix is missing, the script stops with the exact request. It does not
invent travel times.

Outputs
-------
output/tables/r2_plans.csv
output/tables/r2_sites.csv
output/maps/r2_plans.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.optimize import solve_mclp  # noqa: E402

DEFAULT_MATRIX = INTERIM_DIR / "chefchaouen_site_douar_times.parquet"


def weighted_pct(mask: np.ndarray, pop: np.ndarray) -> float:
    return float(100.0 * pop[mask].sum() / pop.sum())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", default=str(DEFAULT_MATRIX))
    ap.add_argument("--suitability-min", type=float, default=0.5)
    ap.add_argument("--time-limit", type=float, default=60.0)
    args = ap.parse_args()
    matrix_path = Path(args.matrix)

    if not matrix_path.exists():
        print("MISSING SITE x DOUAR MATRIX")
        print(f"Expected: {matrix_path}")
        print("\nRequired columns:")
        print("  site_id, douar_code, time_winter_min[, time_summer_min]")
        print("\nSee docs/plan/m2-dependency.md for the exact request to Geo/Platform.")
        sys.exit(2)

    params = load_parameters()
    cost_per_site = float(params.get("costs_mad", {}).get("health_centre", 4_000_000))

    sites = pd.read_parquet(INTERIM_DIR / "candidate_sites_chefchaouen_scored.parquet")
    sites = sites[sites["suitability"] >= args.suitability_min].copy()
    sites = sites[sites["near_existing_health"] == 0].copy()
    if len(sites) < 10:
        print(f"WARNING: only {len(sites)} new sites above the suitability threshold; using all sites.")
        sites = pd.read_parquet(INTERIM_DIR / "candidate_sites_chefchaouen_scored.parquet")

    demand = pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen.parquet")
    demand["douar_code"] = demand["douar_code"].astype(str)
    demand["commune_code"] = demand["commune_code"].astype(str)
    demand = demand.sort_values("douar_code").reset_index(drop=True)
    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    vuln = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median()).to_numpy(dtype=float)
    weights = pop * (1.0 + 0.5 * vuln)
    existing = demand["time_health_centre_winter_moderate_min"].to_numpy(dtype=float)
    equity_mask = vuln >= np.quantile(vuln, 0.8)
    equity_idx = np.where(equity_mask)[0].tolist()

    mat = pd.read_parquet(matrix_path)
    if "time_winter_min" not in mat.columns and "time_min" in mat.columns:
        mat = mat.rename(columns={"time_min": "time_winter_min"})
    required = {"site_id", "douar_code", "time_winter_min"}
    missing = required - set(mat.columns)
    if missing:
        raise KeyError(f"Matrix is missing columns: {sorted(missing)}")
    mat["douar_code"] = mat["douar_code"].astype(str)
    mat["site_id"] = mat["site_id"].astype(str)
    mat = mat[mat["site_id"].isin(sites["site_id"]) & mat["douar_code"].isin(demand["douar_code"])].copy()
    mat["j"] = mat["site_id"].map({s: i for i, s in enumerate(sites["site_id"])})
    mat = mat.dropna(subset=["j"])
    mat["j"] = mat["j"].astype(int)

    plan_rows = []
    site_rows = []
    map_plan = None
    for budget in (4_000_000, 8_000_000, 12_000_000):
        for threshold in (60, 90, 120):
            sub = mat[mat["time_winter_min"] <= threshold]
            cov_map = sub.groupby("douar_code")["j"].apply(list).to_dict()
            coverage_sets = [cov_map.get(d, []) for d in demand["douar_code"]]
            for plan_name, kwargs in (
                ("efficient", {}),
                ("balanced", {"equity_min_fraction": 0.75}),
                ("equity_first", {"equity_first": True, "total_floor_fraction": 0.5}),
            ):
                res = solve_mclp(
                    weights.tolist(),
                    coverage_sets,
                    [cost_per_site] * len(sites),
                    budget,
                    equity_indices=equity_idx,
                    time_limit_s=args.time_limit,
                    **kwargs,
                )
                selected_sites = sites.iloc[res.selected].copy()
                site_time = (
                    mat[mat["j"].isin(res.selected)]
                    .groupby("douar_code")["time_winter_min"].min()
                    .reindex(demand["douar_code"]).to_numpy(dtype=float)
                )
                after = np.where(np.isfinite(site_time), np.minimum(existing, site_time), existing)
                before_cov = existing <= threshold
                after_cov = after <= threshold
                reached = float(pop[(after_cov) & (~before_cov)].sum())
                plan_id = f"{plan_name}_{int(budget/1e6)}M_{threshold}min"
                plan_rows.append({
                    "plan_id": plan_id,
                    "objective": plan_name,
                    "budget_mad": budget,
                    "threshold_min": threshold,
                    "sites_selected": len(res.selected),
                    "cost_used_mad": len(res.selected) * cost_per_site,
                    "coverage_before_pct": weighted_pct(before_cov, pop),
                    "coverage_after_pct": weighted_pct(after_cov, pop),
                    "coverage_gain_pp": weighted_pct(after_cov, pop) - weighted_pct(before_cov, pop),
                    "people_reached": reached,
                    "cost_per_person_mad": (budget / reached) if reached > 0 else None,
                    "most_vulnerable_before_pct": weighted_pct(before_cov & equity_mask, pop),
                    "most_vulnerable_after_pct": weighted_pct(after_cov & equity_mask, pop),
                    "mean_time_before_min": float(np.average(existing, weights=pop)),
                    "mean_time_after_min": float(np.average(after, weights=pop)),
                    "selected_site_ids": ";".join(selected_sites["site_id"].tolist()),
                    "selected_communes": ";".join(sorted(selected_sites["commune_name_fr"].dropna().unique().tolist())),
                    "status": res.status,
                })
                for _, s in selected_sites.iterrows():
                    site_rows.append({
                        "plan_id": plan_id,
                        "site_id": s["site_id"],
                        "commune_code": s["commune_code"],
                        "commune_name_fr": s["commune_name_fr"],
                        "lon": s["lon"], "lat": s["lat"],
                        "suitability": s["suitability"],
                        "cost_mad": cost_per_site,
                    })
                if plan_id == "balanced_8M_90min":
                    map_plan = (plan_id, selected_sites, after_cov, threshold)

    plans = pd.DataFrame(plan_rows)
    sites_df = pd.DataFrame(site_rows)
    plans.to_csv(OUTPUT_DIR / "tables" / "r2_plans.csv", index=False, encoding="utf-8-sig")
    sites_df.to_csv(OUTPUT_DIR / "tables" / "r2_sites.csv", index=False, encoding="utf-8-sig")

    if map_plan:
        plan_id, selected_sites, after_cov, threshold = map_plan
        communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
        prov = communes[communes["province"] == "Chefchaouen"]
        fig, ax = plt.subplots(figsize=(12, 10))
        prov.plot(ax=ax, color="#F9FAFB", edgecolor="#9CA3AF", linewidth=0.8)
        dem = gpd.GeoDataFrame(demand, geometry=gpd.points_from_xy(demand["lon"], demand["lat"]), crs="EPSG:4326")
        dem.plot(ax=ax, color=np.where(after_cov, "#059669", "#DC2626"), markersize=8, alpha=0.6)
        sel = gpd.GeoDataFrame(selected_sites, geometry=gpd.points_from_xy(selected_sites["lon"], selected_sites["lat"]), crs="EPSG:4326")
        sel.plot(ax=ax, color="#111827", marker="*", markersize=260, label="Selected sites")
        ax.set_title(f"R2 — {plan_id} (winter ≤ {threshold} min)", fontsize=14, weight="bold")
        ax.set_axis_off(); ax.legend(loc="lower left")
        plt.tight_layout()
        fig.savefig(OUTPUT_DIR / "maps" / "r2_plans.png", dpi=180, bbox_inches="tight")
        plt.close(fig)

    print(plans[["plan_id", "coverage_before_pct", "coverage_after_pct", "coverage_gain_pp",
                 "people_reached", "most_vulnerable_after_pct", "sites_selected"]].round(2).to_string(index=False))
    print(f"\nwrote {OUTPUT_DIR / 'tables' / 'r2_plans.csv'}")


if __name__ == "__main__":
    main()
