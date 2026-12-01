#!/usr/bin/env python3
"""Stage 12 — sensitivity analysis for R2 in a province.

Re-runs the R2 optimizer one factor at a time around the base case
(8 M MAD, 60 min, 4 M MAD per site, vulnerability weight 0.5):

- threshold: 45 / 60 / 75 min
- budget: 6.4 / 8 / 9.6 M MAD (±20%)
- cost per site: 3.2 / 4 / 4.8 M MAD (±20%)
- vulnerability weight: 0.25 / 0.5 / 0.75
- demand weighting: population vs equal weight per douar
- season: winter vs summer matrix

The question is not whether the selected coordinates are stable (they are
lumpy at 4 M MAD per site). The question is whether the **direction** of the
result survives: 60 min is the binding threshold, and equity-first buys
vulnerable coverage at the cost of total coverage.

Outputs
-------
output/tables/r2_sensitivity.csv
output/tables/r2_sensitivity_summary.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.index import add_eari, attach_official_school_access  # noqa: E402
from rifaccess.optimize import solve_mclp  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402


def weighted_pct(mask: np.ndarray, pop: np.ndarray) -> float:
    return float(100.0 * pop[mask].sum() / pop.sum())


def group_pct(mask: np.ndarray, group: np.ndarray, pop: np.ndarray) -> float:
    denom = pop[group].sum()
    return float(100.0 * pop[mask & group].sum() / denom) if denom > 0 else float("nan")


def evaluate_plan(
    res,
    sites: pd.DataFrame,
    mat: pd.DataFrame,
    demand: pd.DataFrame,
    *,
    time_col: str,
    threshold: float,
    cost_per_site: float,
    pop: np.ndarray,
    equity_mask: np.ndarray,
) -> dict:
    selected_sites = sites.iloc[res.selected].copy()
    site_time = (
        mat[mat["j"].isin(res.selected)]
        .groupby("douar_code")[time_col].min()
        .reindex(demand["douar_code"]).to_numpy(dtype=float)
    )
    existing = demand[f"time_health_centre_{'winter_moderate' if time_col == 'time_winter_min' else 'summer'}_min"].to_numpy(dtype=float)
    after = np.where(np.isfinite(site_time), np.minimum(existing, site_time), existing)
    before_cov = existing <= threshold
    after_cov = after <= threshold
    reach = pop[(after_cov) & (~before_cov)].sum()
    return {
        "sites_selected": len(res.selected),
        "cost_used_mad": len(res.selected) * cost_per_site,
        "coverage_before_pct": weighted_pct(before_cov, pop),
        "coverage_after_pct": weighted_pct(after_cov, pop),
        "coverage_gain_pp": weighted_pct(after_cov, pop) - weighted_pct(before_cov, pop),
        "people_reached": float(reach),
        "cost_per_person_mad": (len(res.selected) * cost_per_site / reach) if reach > 0 else None,
        "uncovered_pop_before": int(pop[~before_cov].sum()),
        "uncovered_pop_after": int(pop[~after_cov].sum()),
        "most_vulnerable_before_pct": group_pct(before_cov, equity_mask, pop),
        "most_vulnerable_after_pct": group_pct(after_cov, equity_mask, pop),
        "most_vulnerable_newly_covered": int(pop[equity_mask & (~before_cov) & after_cov].sum()),
        "selected_site_ids": ";".join(selected_sites["site_id"].tolist()),
        "selected_communes": ";".join(sorted(selected_sites["commune_name_fr"].dropna().unique().tolist())),
        "status": res.status,
        "_selected": set(selected_sites["site_id"].tolist()),
    }


def run_scenario(
    name: str,
    factor: str,
    value,
    *,
    sites: pd.DataFrame,
    demand: pd.DataFrame,
    mat: pd.DataFrame,
    budget: float,
    threshold: float,
    time_col: str,
    vuln_weight: float,
    cost_per_site: float,
    demand_mode: str,
    time_limit: float,
    confidence: str = "all",
    equity_group: str = "intersection",
) -> list[dict]:
    if confidence == "high":
        demand = demand[demand["confidence"].astype(str).str.lower() == "high"].reset_index(drop=True)
    if equity_group == "vulnerability_q5":
        equity_mask = demand["vuln_q5"].to_numpy(dtype=bool)
    elif equity_group == "eari_top20":
        equity_mask = demand["eari_top20"].to_numpy(dtype=bool)
    else:
        equity_mask = demand["equity_intersection"].to_numpy(dtype=bool)
    pop = demand["population"].fillna(0).to_numpy(dtype=float)
    if demand["vulnerability_pct"].notna().any():
        vuln = demand["vulnerability_pct"].fillna(demand["vulnerability_pct"].median()).to_numpy(dtype=float)
    else:
        vuln = np.zeros(len(demand), dtype=float)
    base = pop if demand_mode == "population" else np.ones_like(pop)
    weights = base * (1.0 + vuln_weight * vuln)
    existing = demand[f"time_health_centre_{'winter_moderate' if time_col == 'time_winter_min' else 'summer'}_min"].to_numpy(dtype=float)

    sub = mat[mat[time_col] <= threshold]
    cov_map = sub.groupby("douar_code")["j"].apply(list).to_dict()
    coverage_sets = [cov_map.get(d, []) for d in demand["douar_code"]]
    uncovered = existing > threshold
    weights_thr = weights * uncovered
    equity_idx_thr = np.where(equity_mask & uncovered)[0].tolist()
    eq_total = sum(weights_thr[i] for i in equity_idx_thr)
    groups = sites["commune_code"].astype(str).tolist()

    probe = solve_mclp(
        weights_thr.tolist(), coverage_sets, [cost_per_site] * len(sites),
        budget, equity_indices=equity_idx_thr, equity_first=True,
        site_groups=groups, max_per_group=1, time_limit_s=time_limit, deterministic=True,
    )
    eq_frac = (0.5 * probe.equity_weight / eq_total) if eq_total > 0 else 0.0

    rows = []
    for objective, kwargs in (
        ("efficient", {}),
        ("balanced", {"equity_min_fraction": eq_frac}),
        ("equity_first", {"equity_first": True}),
    ):
        res = solve_mclp(
            weights_thr.tolist(), coverage_sets, [cost_per_site] * len(sites),
            budget, equity_indices=equity_idx_thr,
            site_groups=groups, max_per_group=1,
            time_limit_s=time_limit, deterministic=True, **kwargs,
        )
        out = evaluate_plan(
            res, sites, mat, demand, time_col=time_col, threshold=threshold,
            cost_per_site=cost_per_site, pop=pop, equity_mask=equity_mask,
        )
        out.update({
            "scenario": name, "factor": factor, "value": value,
            "objective": objective, "demand_confidence": confidence,
            "equity_group": equity_group,
        })
        rows.append(out)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    ap.add_argument("--matrix", default=None)
    ap.add_argument("--time-limit", type=float, default=10.0)
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)
    matrix_path = Path(args.matrix) if args.matrix else INTERIM_DIR / f"{slug}_site_douar_times.parquet"
    if not matrix_path.exists():
        sys.exit(f"Missing matrix: {matrix_path}")

    params = load_parameters()
    cost = float(params.get("costs_mad", {}).get("health_centre", 4_000_000))

    sites = pd.read_parquet(INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet")
    sites = sites[sites["near_existing_health"] == 0].copy().reset_index(drop=True)
    if "eligible_for_r2" in sites.columns:
        before_sites = len(sites)
        sites = sites[sites["eligible_for_r2"] == 1].reset_index(drop=True)
        print(f"constraint filter: {len(sites)} of {before_sites} new sites eligible for R2")

    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand["commune_code"] = demand["commune_code"].astype(str)
    official_access = INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"
    if official_access.exists():
        access = pd.read_parquet(official_access)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        demand = attach_official_school_access(demand, access)
    else:
        print("WARNING: official school access missing; EARI/ABI use old Stage 05 school times")
    n_total_demand = len(demand)
    demand = demand[demand["time_health_centre_winter_moderate_min"].notna()].reset_index(drop=True)
    print(
        f"located demand: {len(demand)} of {n_total_demand} douars "
        f"({n_total_demand - len(demand)} unlocated excluded)"
    )
    demand = add_eari(demand, params)
    demand = demand.sort_values("douar_code").reset_index(drop=True)

    mat = pd.read_parquet(matrix_path)
    mat["douar_code"] = normalize_douar_code(mat["douar_code"])
    mat["site_id"] = mat["site_id"].astype(str)
    mat = mat[mat["site_id"].isin(sites["site_id"]) & mat["douar_code"].isin(demand["douar_code"])].copy()
    mat["j"] = mat["site_id"].map({s: i for i, s in enumerate(sites["site_id"])})
    mat = mat.dropna(subset=["j"])
    mat["j"] = mat["j"].astype(int)

    cases = [
        ("base", "reference", "8M / 60min / 4M", dict()),
        ("threshold_45", "threshold_min", 45, dict(threshold=45.0)),
        ("threshold_75", "threshold_min", 75, dict(threshold=75.0)),
        ("budget_6.4M", "budget_mad", 6_400_000, dict(budget=6_400_000.0)),
        ("budget_9.6M", "budget_mad", 9_600_000, dict(budget=9_600_000.0)),
        ("cost_3.2M", "cost_per_site_mad", 3_200_000, dict(cost_per_site=3_200_000.0)),
        ("cost_4.8M", "cost_per_site_mad", 4_800_000, dict(cost_per_site=4_800_000.0)),
        ("vuln_weight_0.25", "vuln_weight", 0.25, dict(vuln_weight=0.25)),
        ("vuln_weight_0.75", "vuln_weight", 0.75, dict(vuln_weight=0.75)),
        ("equal_douar_weights", "demand_mode", "equal", dict(demand_mode="equal")),
        ("summer_season", "season", "summer", dict(time_col="time_summer_min")),
        ("confidence_high", "demand_confidence", "high", dict(confidence="high")),
        ("equity_vulnerability_q5", "equity_group", "vulnerability_q5", dict(equity_group="vulnerability_q5")),
        ("equity_eari_top20", "equity_group", "eari_top20", dict(equity_group="eari_top20")),
    ]

    rows: list[dict] = []
    for name, factor, value, override in cases:
        cfg = dict(
            budget=8_000_000.0, threshold=60.0, time_col="time_winter_min",
            vuln_weight=0.5, cost_per_site=cost, demand_mode="population",
            confidence="all", equity_group="intersection",
        )
        cfg.update(override)
        if cfg["time_col"] not in mat.columns:
            print(f"skip {name}: {cfg['time_col']} missing")
            continue
        print(f"running {name} ...", flush=True)
        rows.extend(run_scenario(
            name, factor, value, sites=sites, demand=demand, mat=mat,
            time_limit=args.time_limit, **cfg,
        ))

    out = pd.DataFrame(rows)
    base_sites = {
        obj: set(out.loc[(out.scenario == "base") & (out.objective == obj), "_selected"].iloc[0])
        for obj in ("efficient", "balanced", "equity_first")
    }
    out["overlap_with_base"] = [
        len(sel & base_sites[obj]) / len(sel | base_sites[obj]) if (sel | base_sites[obj]) else 1.0
        for sel, obj in zip(out["_selected"], out["objective"])
    ]
    out["base_sites_retained"] = [
        base_sites[obj].issubset(sel) for sel, obj in zip(out["_selected"], out["objective"])
    ]
    out = out.drop(columns=["_selected"])
    sensitivity_name = scoped_name("r2_sensitivity", slug)
    summary_name = scoped_name("r2_sensitivity_summary", slug)
    out.to_csv(OUTPUT_DIR / "tables" / f"{sensitivity_name}.csv", index=False, encoding="utf-8-sig")

    summary = (
        out.pivot_table(index=["scenario", "factor", "value"], columns="objective",
                        values=["coverage_gain_pp", "most_vulnerable_newly_covered", "people_reached"])
        .round(2)
    )
    summary.to_csv(OUTPUT_DIR / "tables" / f"{summary_name}.csv", encoding="utf-8-sig")

    show = out[out.scenario.isin(["base", "threshold_45", "threshold_75", "budget_6.4M",
                                  "budget_9.6M", "vuln_weight_0.25", "vuln_weight_0.75",
                                  "summer_season"])]
    print("\n=== R2 sensitivity (60-min base unless stated) ===")
    print(show[["scenario", "objective", "sites_selected", "coverage_gain_pp",
                "people_reached", "most_vulnerable_newly_covered",
                "overlap_with_base"]].round(2).to_string(index=False))
    print(f"\nwrote {OUTPUT_DIR / 'tables' / f'{sensitivity_name}.csv'}")


if __name__ == "__main__":
    main()
