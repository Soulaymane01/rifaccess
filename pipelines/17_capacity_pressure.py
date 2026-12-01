#!/usr/bin/env python3
"""Stage 17 — capacity-pressure diagnostic for health siting in a province.

No open source in the repo publishes beds or staff. This script does **not**
invent them. It uses the existing Stage 05 relative supply weights to show how
much population a facility would serve per unit of relative supply, both for the
existing network and for each selected R2 site.

The new-site weight (0.5, "other centre") is the same assumption already used
by Stage 05. The output is a screening diagnostic, not a capacity constraint.

Outputs
-------
output/tables/health_capacity_pressure.csv
output/tables/r2_capacity_pressure.csv
output/tables/capacity_pressure_summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

NEW_SITE_SUPPLY_WEIGHT = 0.5  # "other centre" Stage 05 assumption


def existing_pressure(slug: str) -> pd.DataFrame:
    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand = demand[demand["time_health_centre_winter_moderate_min"].notna()].reset_index(drop=True)
    capacity = pd.read_csv(INTERIM_DIR / f"health_facility_capacity_{slug}.csv")

    df = demand[[
        "douar_code",
        "population",
        "nearest_health_facility_id",
        "nearest_health_facility_name",
        "time_health_centre_winter_moderate_min",
    ]].copy()
    df["population"] = df["population"].fillna(0.0)
    df["within_60"] = df["time_health_centre_winter_moderate_min"] <= 60

    grouped = df.groupby("nearest_health_facility_id", dropna=False).agg(
        assigned_population=("population", "sum"),
        population_within_60=("population", lambda s: s[df.loc[s.index, "within_60"]].sum()),
        douars=("douar_code", "nunique"),
    ).reset_index().rename(columns={"nearest_health_facility_id": "facility_id"})

    out = grouped.merge(
        capacity[["facility_id", "name", "category", "stage05_supply_weight"]],
        on="facility_id",
        how="left",
    )
    out["stage05_supply_weight"] = out["stage05_supply_weight"].fillna(0.5)
    out["demand_per_supply"] = out["assigned_population"] / out["stage05_supply_weight"]
    out["within60_per_supply"] = out["population_within_60"] / out["stage05_supply_weight"]
    out["pressure_rank"] = out["demand_per_supply"].rank(ascending=False, method="min").astype(int)
    out["source"] = np.where(out["name"].isna(), "nearest_facility_not_in_capacity_table", "capacity_table")
    return out.sort_values("demand_per_supply", ascending=False).reset_index(drop=True)


def selected_site_pressure(slug: str) -> pd.DataFrame:
    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    demand = demand[demand["time_health_centre_winter_moderate_min"].notna()].copy()
    demand = demand[[
        "douar_code",
        "population",
        "time_health_centre_winter_moderate_min",
    ]].copy()
    demand["population"] = demand["population"].fillna(0.0)

    plans = pd.read_csv(OUTPUT_DIR / "tables" / f"{scoped_name('r2_plans', slug)}.csv")
    sites_path = OUTPUT_DIR / "tables" / f"{scoped_name('r2_sites', slug)}.csv"
    if not sites_path.exists() or sites_path.stat().st_size < 2:
        return pd.DataFrame(columns=[
            "plan_id", "site_id", "commune_name_fr", "constraint_status",
            "newly_assigned_population", "douars", "threshold_min", "objective",
            "supply_weight_assumption", "demand_per_supply",
            "pressure_vs_existing_median", "overload_flag",
        ])
    sites = pd.read_csv(sites_path)
    matrix = pd.read_parquet(INTERIM_DIR / f"{slug}_site_douar_times.parquet")
    matrix["douar_code"] = normalize_douar_code(matrix["douar_code"])
    matrix["site_id"] = matrix["site_id"].astype(str)

    rows = []
    for _, plan in plans.iterrows():
        threshold = int(plan["threshold_min"])
        selected = sites[sites["plan_id"] == plan["plan_id"]].copy()
        if selected.empty:
            continue
        selected_ids = set(selected["site_id"])
        m = matrix[
            matrix["site_id"].isin(selected_ids)
            & (matrix["time_winter_min"] <= threshold)
        ].copy()
        if m.empty:
            continue
        # Assign each currently-uncovered douar to its fastest selected site.
        m = m.merge(
            demand[["douar_code", "population", "time_health_centre_winter_moderate_min"]],
            on="douar_code",
            how="left",
        )
        uncovered = m["time_health_centre_winter_moderate_min"] > threshold
        m = m[uncovered].sort_values(["douar_code", "time_winter_min"])
        assigned = m.drop_duplicates("douar_code", keep="first")
        per_site = assigned.groupby("site_id").agg(
            newly_assigned_population=("population", "sum"),
            douars=("douar_code", "nunique"),
        ).reset_index()
        per_site = selected[["plan_id", "site_id", "commune_name_fr", "constraint_status"]].merge(
            per_site, on="site_id", how="left"
        )
        per_site["newly_assigned_population"] = per_site["newly_assigned_population"].fillna(0.0)
        per_site["douars"] = per_site["douars"].fillna(0).astype(int)
        per_site["threshold_min"] = threshold
        per_site["objective"] = plan["objective"]
        per_site["supply_weight_assumption"] = NEW_SITE_SUPPLY_WEIGHT
        per_site["demand_per_supply"] = (
            per_site["newly_assigned_population"] / NEW_SITE_SUPPLY_WEIGHT
        )
        rows.append(per_site)

    if not rows:
        return pd.DataFrame()
    out = pd.concat(rows, ignore_index=True)
    existing = existing_pressure(slug)
    median_pressure = float(existing["demand_per_supply"].median())
    out["pressure_vs_existing_median"] = out["demand_per_supply"] / median_pressure
    out["overload_flag"] = (out["pressure_vs_existing_median"] >= 2.0).astype(int)
    return out.sort_values(
        ["plan_id", "demand_per_supply"], ascending=[True, False]
    ).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    existing = existing_pressure(slug)
    selected = selected_site_pressure(slug)

    existing_name = scoped_name("health_capacity_pressure", slug)
    selected_name = scoped_name("r2_capacity_pressure", slug)
    summary_name = scoped_name("capacity_pressure_summary", slug)
    existing.to_csv(
        OUTPUT_DIR / "tables" / f"{existing_name}.csv",
        index=False, encoding="utf-8-sig",
    )
    selected.to_csv(
        OUTPUT_DIR / "tables" / f"{selected_name}.csv",
        index=False, encoding="utf-8-sig",
    )
    summary = {
        "existing_facilities": int(len(existing)),
        "existing_assigned_population": float(existing["assigned_population"].sum()),
        "existing_median_demand_per_supply": float(existing["demand_per_supply"].median()),
        "existing_p90_demand_per_supply": float(existing["demand_per_supply"].quantile(0.9)),
        "selected_site_rows": int(len(selected)),
        "new_site_supply_weight_assumption": NEW_SITE_SUPPLY_WEIGHT,
        "selected_overload_sites": int(selected["overload_flag"].sum()) if len(selected) else 0,
        "note": (
            "No beds/staff data. Relative supply weights are the existing Stage 05 "
            "assumptions. New-site pressure uses 0.5 as an 'other centre' proxy. "
            "This is a screening diagnostic, not a capacity constraint."
        ),
    }
    (OUTPUT_DIR / "tables" / f"{summary_name}.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(f"existing facilities: {len(existing)}")
    print(existing.head(8)[[
        "facility_id", "name", "category", "assigned_population",
        "stage05_supply_weight", "demand_per_supply", "pressure_rank",
    ]].round(1).to_string(index=False))
    print(f"\nselected-site rows: {len(selected)}; overload flags: {summary['selected_overload_sites']}")
    print(f"wrote {OUTPUT_DIR / 'tables' / f'{existing_name}.csv'}")
    print(f"wrote {OUTPUT_DIR / 'tables' / f'{selected_name}.csv'}")


if __name__ == "__main__":
    main()
