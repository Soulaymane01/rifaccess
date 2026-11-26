#!/usr/bin/env python3
"""Stage 11 — constrained facility placement (R2).

This script chooses a portfolio of candidate sites under a budget and equity
constraint. It requires a **site × douar travel-time matrix** produced from the
Stage 05 road graph:

    data/interim/chefchaouen_site_douar_times.parquet
    columns: site_id, douar_code, time_winter_min[, time_summer_min]

If the matrix is missing, the script stops with the exact request. It does not
invent travel times. Candidate sites are restricted to Stage 05c
``eligible_for_r2`` when that column is present.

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

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.index import add_eari, attach_official_school_access  # noqa: E402
from rifaccess.optimize import solve_mclp  # noqa: E402

DEFAULT_MATRIX = INTERIM_DIR / "chefchaouen_site_douar_times.parquet"


def weighted_pct(mask: np.ndarray, pop: np.ndarray) -> float:
    return float(100.0 * pop[mask].sum() / pop.sum())


def group_pct(mask: np.ndarray, group: np.ndarray, pop: np.ndarray) -> float:
    denom = pop[group].sum()
    return float(100.0 * pop[mask & group].sum() / denom) if denom > 0 else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", default=str(DEFAULT_MATRIX))
    ap.add_argument(
        "--confidence", choices=("high", "all"), default="all",
        help="Primary siting demand: all douars (D-015) or high-confidence only (sensitivity).",
    )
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
    # The M2 score is a presence prior, not a gate: it is near zero for most
    # unbuilt sites. Use the feasible new sites and let coverage decide.
    sites = sites[sites["near_existing_health"] == 0].copy()
    if "eligible_for_r2" in sites.columns:
        before_sites = len(sites)
        sites = sites[sites["eligible_for_r2"] == 1].reset_index(drop=True)
        print(f"constraint filter: {len(sites)} of {before_sites} new sites eligible for R2")
    print(f"new candidate sites: {len(sites)} (M2 score kept as a descriptive reason, not a filter)")

    demand = pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    official_access = INTERIM_DIR / "douars_access_chefchaouen_official_schools.parquet"
    if official_access.exists():
        access = pd.read_parquet(official_access)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        demand = attach_official_school_access(demand, access)
        print(f"official school access: {len(access)} douars (EARI/ABI use official school times)")
    else:
        print("WARNING: official school access missing; EARI/ABI use old Stage 05 school times")
    demand = add_eari(demand, params)
    n_all = len(demand)
    if args.confidence == "high":
        demand = demand[demand["confidence"].astype(str).str.lower() == "high"].copy()
    demand = demand.sort_values("douar_code").reset_index(drop=True)
    print(f"demand: {len(demand)} douars ({args.confidence} confidence; {n_all - len(demand)} excluded)")
    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    vuln = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median()).to_numpy(dtype=float)
    weights = pop * (1.0 + 0.5 * vuln)
    existing = demand["time_health_centre_winter_moderate_min"].to_numpy(dtype=float)
    equity_mask = demand["equity_intersection"].to_numpy(dtype=bool)
    equity_idx = np.where(equity_mask)[0].tolist()
    print(f"equity group (vulnerability ∩ EARI): {equity_idx.__len__()} douars, "
          f"{int(pop[equity_mask].sum()):,} people")

    mat = pd.read_parquet(matrix_path)
    if "time_winter_min" not in mat.columns and "time_min" in mat.columns:
        mat = mat.rename(columns={"time_min": "time_winter_min"})
    required = {"site_id", "douar_code", "time_winter_min"}
    missing = required - set(mat.columns)
    if missing:
        raise KeyError(f"Matrix is missing columns: {sorted(missing)}")
    mat["douar_code"] = normalize_douar_code(mat["douar_code"])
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
            uncovered = existing > threshold
            weights_thr = weights * uncovered
            equity_idx_thr = np.where(equity_mask & uncovered)[0].tolist()
            eq_total = sum(weights_thr[i] for i in equity_idx_thr)
            eq_probe = solve_mclp(
                weights_thr.tolist(), coverage_sets, [cost_per_site] * len(sites),
                budget, equity_indices=equity_idx_thr, equity_first=True,
                site_groups=sites["commune_code"].astype(str).tolist(), max_per_group=1,
                time_limit_s=args.time_limit, deterministic=True,
            )
            eq_frac = (0.5 * eq_probe.equity_weight / eq_total) if eq_total > 0 else 0.0
            for plan_name, kwargs in (
                ("efficient", {}),
                ("balanced", {"equity_min_fraction": eq_frac}),
                ("equity_first", {"equity_first": True}),
            ):
                res = solve_mclp(
                    weights_thr.tolist(),
                    coverage_sets,
                    [cost_per_site] * len(sites),
                    budget,
                    equity_indices=equity_idx_thr,
                    site_groups=sites["commune_code"].astype(str).tolist(), max_per_group=1,
                    time_limit_s=args.time_limit, deterministic=True,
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
                    "equity_group": "vulnerability_intersection_eari",
                    "demand_confidence": args.confidence,
                    "budget_mad": budget,
                    "threshold_min": threshold,
                    "sites_selected": len(res.selected),
                    "cost_used_mad": len(res.selected) * cost_per_site,
                    "coverage_before_pct": weighted_pct(before_cov, pop),
                    "coverage_after_pct": weighted_pct(after_cov, pop),
                    "coverage_gain_pp": weighted_pct(after_cov, pop) - weighted_pct(before_cov, pop),
                    "people_reached": reached,
                    "cost_per_person_mad": ((len(res.selected) * cost_per_site) / reached) if reached > 0 else None,
                    "uncovered_pop_before": int(pop[uncovered].sum()),
                    "uncovered_pop_after": int(pop[~after_cov].sum()),
                    "most_vulnerable_before_pct": group_pct(before_cov, equity_mask, pop),
                    "most_vulnerable_after_pct": group_pct(after_cov, equity_mask, pop),
                    "most_vulnerable_newly_covered": int(pop[equity_mask & (~before_cov) & after_cov].sum()),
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
                        **{
                            c: s[c] for c in (
                                "constraint_status", "in_protected_area_osm",
                                "in_forest_osm", "flood_zone_100yr_jrc",
                                "flood_zone_500yr_jrc", "dist_river_m",
                            ) if c in selected_sites.columns
                        },
                    })
                if len(res.selected) > 0:
                    preferred = plan_name == "balanced" and budget == 8_000_000 and threshold == 60
                    if map_plan is None or preferred:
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
        sel.plot(ax=ax, color="#111827", marker="*", markersize=260)
        from matplotlib.lines import Line2D
        handles = [
            Line2D([0], [0], marker="o", linestyle="", color="#059669", markersize=7, label=f"Covered within {threshold} min"),
            Line2D([0], [0], marker="o", linestyle="", color="#DC2626", markersize=7, label=f"Still beyond {threshold} min"),
            Line2D([0], [0], marker="*", linestyle="", color="#111827", markersize=14, label="Selected sites"),
        ]
        ax.set_title(f"R2 — {plan_id} ({args.confidence} demand, winter ≤ {threshold} min)", fontsize=14, weight="bold")
        ax.set_axis_off(); ax.legend(handles=handles, loc="lower left")
        plt.tight_layout()
        fig.savefig(OUTPUT_DIR / "maps" / "r2_plans.png", dpi=180, bbox_inches="tight")
        plt.close(fig)

    print(plans[["plan_id", "coverage_before_pct", "coverage_after_pct", "coverage_gain_pp",
                 "people_reached", "most_vulnerable_after_pct", "sites_selected"]].round(2).to_string(index=False))
    print(f"\nwrote {OUTPUT_DIR / 'tables' / 'r2_plans.csv'}")


if __name__ == "__main__":
    main()
