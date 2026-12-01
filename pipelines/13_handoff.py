#!/usr/bin/env python3
"""Stage 13 — stable handoff package for the dashboard/API (per province).

Produces a small, versioned set of flat files with stable column names so the
platform/frontend can build the R1 map, village cards and R2 scenario views
without reading the research pipeline internals.

Outputs (all UTF-8 CSV, no BOM):
    output/handoff/r1_villages.csv     one row per douar (792; 580 located)
    output/handoff/r1_communes.csv     one row per commune (27)
    output/handoff/r2_plans.csv        27 scenarios
    output/handoff/r2_sites.csv        selected sites per scenario
    output/handoff/manifest.json       schema, counts, headline, caveats
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, load_parameters  # noqa: E402
from rifaccess.demographics import allocate_primary_age, load_primary_age_by_commune  # noqa: E402
from rifaccess.index import (  # noqa: E402
    add_access_burden,
    add_eari,
    add_school_eari,
    attach_official_school_access,
)
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402

SCHEMA_VERSION = "1.6.0"


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def json_safe(value):
    """Make numpy/pandas scalars JSON-compatible and turn NaN into null."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)
    handoff = OUTPUT_DIR / "handoff" if slug == "chefchaouen" else OUTPUT_DIR / "handoff" / slug
    handoff.mkdir(parents=True, exist_ok=True)
    params = load_parameters()

    villages = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    preds = pd.read_csv(OUTPUT_DIR / "tables" / f"{scoped_name('m1_predictions', slug)}.csv")
    for frame in (villages, preds):
        frame["douar_code"] = normalize_douar_code(frame["douar_code"])

    # The official school times must be attached before EARI/ABI: both indices
    # include primary-school access, and mixing old school times with official
    # ones would make the handoff internally inconsistent.
    official_access = INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"
    has_official_access = official_access.exists()
    if has_official_access:
        access = pd.read_parquet(official_access)
        access["douar_code"] = normalize_douar_code(access["douar_code"])
        villages = attach_official_school_access(villages, access)
    else:
        print("WARNING: official school access missing; EARI/ABI use old Stage 05 school times")

    primary = load_primary_age_by_commune(set(villages["commune_code"]))
    villages = allocate_primary_age(villages, primary)
    print(f"primary-age demand: {villages['primary_age_population'].sum():,.0f} children (HCP 7-12)")

    # EARI/ABI are defined only for located douars. Compute them on that
    # subset, then merge the derived fields back so unlocated rows stay blank.
    villages_all = villages.copy()
    located = villages_all["time_health_centre_winter_moderate_min"].notna()
    villages_loc = villages_all[located].copy()
    villages_loc = add_eari(villages_loc, params)
    villages_loc = add_access_burden(
        villages_loc, params, primary_children=villages_loc["primary_age_population"]
    )
    if has_official_access:
        villages_loc = add_school_eari(
            villages_loc, params, need_share=villages_loc["primary_age_share"]
        )
    else:
        print("WARNING: official school access missing; school EARI not added to handoff")
    derived = [c for c in villages_loc.columns if c not in villages_all.columns]
    villages = villages_all.merge(
        villages_loc[["douar_code", *derived]], on="douar_code", how="left", validate="one_to_one"
    )

    v = pd.DataFrame({
        "douar_code": villages["douar_code"],
        "douar_name_ar": villages["douar_ar"],
        "commune_code": villages["commune_code"].astype(str),
        "commune_name_fr": villages["commune_fr"],
        "province": villages["province_fr"],
        "lat": villages["lat"],
        "lon": villages["lon"],
        "geolocation_confidence": villages["confidence"],
        "population": villages["population"],
        "households": villages["households"],
        "vulnerability_pct": villages["vulnerability_pct"],
        "share_under_15": villages["share_under_15"],
        "share_60_plus": villages["share_60_plus"],
        "primary_age_population": villages["primary_age_population"],
        "primary_age_share": villages["primary_age_share"],
        "primary_enrollment_pct": villages["primary_enrollment_pct"],
        "time_health_winter_min": villages["time_health_centre_winter_moderate_min"],
        "time_health_summer_min": villages["time_health_centre_summer_min"],
        "time_primary_school_winter_min": villages["time_primary_school_winter_moderate_min"],
        "time_college_winter_min": villages["time_college_winter_moderate_min"],
        "time_hospital_winter_min": villages["time_hospital_winter_moderate_min"],
        "time_road_winter_min": villages["time_road_winter_moderate_min"],
        "isolation_score_winter": villages["isolation_score_winter_moderate"],
        "isolated_flag_winter": villages["isolated_flag_winter_moderate"].astype("Int64"),
        "rai_classic": villages["rai_classic_flag"].astype("Int64"),
        "rai_time_winter": villages["rai_time_winter_moderate_flag"].astype("Int64"),
        "reasons_winter": villages["reason_codes_winter"],
        "eari": villages["eari"],
        "eari_rank": villages["eari_rank"].astype("Int64"),
        "eari_top20": villages["eari_top20"].astype("Int64"),
        "equity_intersection": villages["equity_intersection"].astype("Int64"),
        "service_bundle": villages["service_bundle"],
        "access_deficit": villages["access_deficit"],
        "seasonal_penalty": villages["seasonal_penalty"],
        "capacity_gap": villages["capacity_gap"],
        "abi_total": villages["abi_total"],
        "abi_per_capita": villages["abi_per_capita"],
        "school_eari": villages["school_eari"] if "school_eari" in villages else np.nan,
        "school_eari_rank": villages["school_eari_rank"].astype("Int64") if "school_eari_rank" in villages else np.nan,
        "school_eari_top20": villages["school_eari_top20"].astype("Int64") if "school_eari_top20" in villages else np.nan,
        "school_equity_intersection": villages["school_equity_intersection"].astype("Int64") if "school_equity_intersection" in villages else np.nan,
        "school_access_deficit": villages["school_access_deficit"] if "school_access_deficit" in villages else np.nan,
        "school_seasonal_penalty": villages["school_seasonal_penalty"] if "school_seasonal_penalty" in villages else np.nan,
        "nearest_primary_school_id": villages["nearest_primary_school_id"] if "nearest_primary_school_id" in villages else np.nan,
        "nearest_primary_school_name": villages["nearest_primary_school_name"] if "nearest_primary_school_name" in villages else np.nan,
    })
    v = v.merge(
        preds[["douar_code", "m1_pred_cv", "m1_q10_cv", "m1_q90_cv", "m1_interval_width", "m1_residual"]],
        on="douar_code", how="left", validate="one_to_one",
    )
    v = v.rename(columns={
        "m1_pred_cv": "m1_pred_winter_min",
        "m1_q10_cv": "m1_p10_winter_min",
        "m1_q90_cv": "m1_q90_winter_min",
        "m1_interval_width": "m1_interval_width_min",
        "m1_residual": "m1_residual_min",
    })
    v["isolation_rank"] = v["isolation_score_winter"].rank(method="min", ascending=False).astype("Int64")
    v = clean_columns(v).sort_values("douar_code").reset_index(drop=True)

    # Commune view: what the dashboard summary cards need.
    def commune_view(g: pd.DataFrame) -> pd.Series:
        p = g["population"].fillna(0).to_numpy(dtype=float)
        winter = g["time_health_winter_min"].to_numpy(dtype=float)
        summer = g["time_health_summer_min"].to_numpy(dtype=float)
        located = np.isfinite(winter) & np.isfinite(summer)
        p_loc = p[located]
        w_loc = winter[located]
        s_loc = summer[located]

        def weighted_mean(values) -> float:
            values = np.asarray(values, dtype=float)
            valid = np.isfinite(values) & np.isfinite(p)
            return float(np.average(values[valid], weights=p[valid])) if valid.any() and p[valid].sum() > 0 else np.nan

        eq = g["equity_intersection"].fillna(0).to_numpy(dtype=int).astype(bool)
        school_eq = (
            g["school_equity_intersection"].fillna(0).to_numpy(dtype=int).astype(bool)
            if "school_equity_intersection" in g
            else np.zeros(len(g), dtype=bool)
        )
        return pd.Series({
            "douars": len(g),
            "douars_located": int(located.sum()),
            "douars_unlocated": int((~located).sum()),
            "population": float(p.sum()),
            "population_located": float(p_loc.sum()),
            "population_unlocated": float(p[~located].sum()),
            "pct_douars_high_confidence": float(100.0 * (g["geolocation_confidence"] == "high").mean()),
            "pct_douars_located": float(100.0 * located.mean()),
            "pct_covered_60_winter": float(100.0 * p_loc[w_loc <= 60].sum() / p_loc.sum()) if p_loc.sum() else np.nan,
            "pct_covered_60_summer": float(100.0 * p_loc[s_loc <= 60].sum() / p_loc.sum()) if p_loc.sum() else np.nan,
            "population_beyond_60_winter": int(p_loc[w_loc > 60].sum()),
            "mean_time_health_winter_min": weighted_mean(winter),
            "mean_vulnerability_pct": weighted_mean(g["vulnerability_pct"]),
            "mean_isolation_score_winter": float(g["isolation_score_winter"].mean()),
            "mean_eari": weighted_mean(g["eari"]),
            "equity_intersection_douars": int(eq.sum()),
            "equity_intersection_population": int(p[eq].sum()),
            "primary_age_population": float(g["primary_age_population"].sum()),
            "mean_primary_enrollment_pct": weighted_mean(g["primary_enrollment_pct"]),
            "mean_school_eari": weighted_mean(g["school_eari"]) if "school_eari" in g else np.nan,
            "school_equity_intersection_douars": int(school_eq.sum()),
            "school_equity_intersection_population": int(p[school_eq].sum()),
            "school_equity_intersection_children": float(g.loc[school_eq, "primary_age_population"].sum()),
        })

    c = (
        v.groupby(["commune_code", "commune_name_fr"], as_index=False)
        .apply(commune_view, include_groups=False)
        .reset_index(drop=True)
    )
    for col in ("douars", "douars_located", "douars_unlocated"):
        c[col] = c[col].astype(int)
    for col in (
        "population", "population_located", "population_unlocated",
        "population_beyond_60_winter", "equity_intersection_douars",
        "equity_intersection_population", "school_equity_intersection_douars",
        "school_equity_intersection_population",
    ):
        c[col] = c[col].round().astype("Int64")

    ranking = pd.read_csv(INTERIM_DIR / f"communes_access_{slug}.csv")
    ranking["commune_code"] = ranking["commune_code"].astype(str)
    c = c.merge(
        ranking[["commune_code", "priority_rank"]].rename(columns={"priority_rank": "r1_priority_rank"}),
        on="commune_code", how="left",
    )
    c = clean_columns(c).sort_values("r1_priority_rank").reset_index(drop=True)

    plans = pd.read_csv(OUTPUT_DIR / "tables" / f"{scoped_name('r2_plans', slug)}.csv")
    sites = pd.read_csv(OUTPUT_DIR / "tables" / f"{scoped_name('r2_sites', slug)}.csv")
    plans["display_name"] = plans["objective"].map({
        "efficient": "Efficient", "balanced": "Balanced", "equity_first": "Equity-first",
    })
    plans["province"] = province
    sites["province"] = province

    school_plans = None
    school_sites = None
    school_plans_path = OUTPUT_DIR / "tables" / f"{scoped_name('school_plans', slug)}.csv"
    school_sites_path = OUTPUT_DIR / "tables" / f"{scoped_name('school_sites', slug)}.csv"
    if school_plans_path.exists() and school_sites_path.exists():
        school_plans = pd.read_csv(school_plans_path)
        school_sites = pd.read_csv(school_sites_path)
        school_plans["display_name"] = school_plans["objective"].map({
            "efficient": "Efficient", "balanced": "Balanced", "equity_first": "Equity-first",
        })
        school_plans["province"] = province
        school_sites["province"] = province

    v.to_csv(handoff / "r1_villages.csv", index=False, encoding="utf-8")
    c.to_csv(handoff / "r1_communes.csv", index=False, encoding="utf-8")
    plans.to_csv(handoff / "r2_plans.csv", index=False, encoding="utf-8")
    sites.to_csv(handoff / "r2_sites.csv", index=False, encoding="utf-8")
    if school_plans is not None:
        school_plans.to_csv(handoff / "school_plans.csv", index=False, encoding="utf-8")
        school_sites.to_csv(handoff / "school_sites.csv", index=False, encoding="utf-8")

    desk = json.loads(
        (OUTPUT_DIR / "tables" / f"{scoped_name('desk_validation_summary', slug)}.json").read_text()
    )
    rai = {row["confidence"]: row for row in desk["rai_by_confidence"]}
    m1 = {row["confidence"]: row for row in desk["m1_by_confidence"]}
    base = plans[(plans["budget_mad"] == 8_000_000) & (plans["threshold_min"] == 60)]

    files = {
        "r1_villages.csv": {"rows": len(v), "columns": list(v.columns)},
        "r1_communes.csv": {"rows": len(c), "columns": list(c.columns)},
        "r2_plans.csv": {"rows": len(plans), "columns": list(plans.columns)},
        "r2_sites.csv": {"rows": len(sites), "columns": list(sites.columns)},
    }
    headline = {
        "r1_douars_total": int(len(v)),
        "r1_douars_located": int(v["lat"].notna().sum()),
        "r1_douars_unlocated": int(v["lat"].isna().sum()),
        "r1_population_total": int(v["population"].sum()),
        "r1_population_unlocated": int(v.loc[v["lat"].isna(), "population"].sum()),
        "r1_gap_winter_all_pp": round(rai["all"]["gap_winter_pp"], 1),
        "r1_gap_winter_high_confidence_pp": round(rai["high"]["gap_winter_pp"], 1),
        "m1_mae_all_min": round(m1["all"]["mae"], 1),
        "m1_mae_high_min": round(m1["high"]["mae"], 1),
        "m1_r2_all": round(m1["all"]["r2"], 2),
        "m1_interval_80_coverage": round(m1["all"]["coverage_80"], 3),
        "r2_binding_threshold_min": 60,
        "r2_demand_confidence": str(plans["demand_confidence"].iloc[0]) if "demand_confidence" in plans else "all",
        "r2_equity_group": str(plans["equity_group"].iloc[0]) if "equity_group" in plans else "vulnerability_intersection_eari",
        "r1_school_eari": {
            "mean": round(float(v["school_eari"].mean()), 2) if "school_eari" in v else None,
            "top20_douars": int(v["school_eari_top20"].sum()) if "school_eari_top20" in v else 0,
            "equity_intersection_douars": int(v["school_equity_intersection"].sum()) if "school_equity_intersection" in v else 0,
            "equity_intersection_population": int(v.loc[v["school_equity_intersection"] == 1, "population"].sum()) if "school_equity_intersection" in v else 0,
            "equity_intersection_children": int(villages.loc[villages["school_equity_intersection"] == 1, "primary_age_population"].sum()) if "school_equity_intersection" in villages else 0,
        },
        "r1_eari": {
            "mean": round(float(v["eari"].mean()), 2),
            "median": round(float(v["eari"].median()), 2),
            "top20_douars": int(v["eari_top20"].sum()),
            "equity_intersection_douars": int(v["equity_intersection"].sum()),
            "equity_intersection_population": int(v.loc[v["equity_intersection"] == 1, "population"].sum()),
        },
        "r2_plans_total": int(len(plans)),
        "r2_base_8m_60min": {
            row["objective"]: {
                "sites": int(row["sites_selected"]),
                "coverage_gain_pp": round(float(row["coverage_gain_pp"]), 2),
                "people_reached": int(row["people_reached"]),
                "vulnerable_newly_covered": int(row["most_vulnerable_newly_covered"]),
                "selected_site_ids": row["selected_site_ids"],
            }
            for _, row in base.iterrows()
        },
    }
    if school_plans is not None:
        files["school_plans.csv"] = {"rows": len(school_plans), "columns": list(school_plans.columns)}
        files["school_sites.csv"] = {"rows": len(school_sites), "columns": list(school_sites.columns)}
        scv = pd.read_csv(OUTPUT_DIR / "tables" / f"{scoped_name('school_m2_cv', slug)}.csv")
        sbase = school_plans[(school_plans["budget_mad"] == 4_000_000) & (school_plans["threshold_min"] == 30)]
        headline["school"] = {
            "baseline_primary_age_coverage_30min_pct": round(float(sbase["coverage_before_pct"].iloc[0]), 1),
            "children_beyond_30min": int(sbase["uncovered_children_before"].iloc[0]),
            "m2_spatial_auc": round(float(scv["auc"].iloc[0]), 3),
            "binding_threshold_min": 30,
            "demand_confidence": str(school_plans["demand_confidence"].iloc[0]) if "demand_confidence" in school_plans else "all",
            "equity_group": str(school_plans["equity_group"].iloc[0]) if "equity_group" in school_plans else "primary_age_intersection_school_eari",
            "equity_group_children": int(villages.loc[villages["school_equity_intersection"] == 1, "primary_age_population"].sum()) if "school_equity_intersection" in villages else 0,
            "base_4m_30min": {
                row["objective"]: {
                    "sites": int(row["sites_selected"]),
                    "coverage_gain_pp": round(float(row["coverage_gain_pp"]), 2),
                    "children_reached": int(round(float(row["children_reached"]))),
                    "vulnerable_children_newly_covered": int(row["vulnerable_children_newly_covered"]),
                    "selected_site_ids": row["selected_site_ids"],
                }
                for _, row in sbase.iterrows()
            },
        }

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "province": province,
        "crs": "EPSG:4326 for lat/lon; times in minutes; costs in MAD",
        "files": files,
        "headline": headline,
        "assumptions": [
            "4,000,000 MAD per health centre (capital cost only) [ASSUMPTION]",
            "60 min winter health-centre time is the policy threshold",
            "one new site per commune",
            "a facility covers all demand within the threshold (no capacity limit)",
            "R1 keeps the old isolation score as the reference; EARI is the priority/display index",
            "R2 equity group is vulnerability ∩ EARI (not the vulnerability quintile alone)",
            "R2 primary siting uses all demand points; high-confidence-only is a sensitivity",
            "R2 excludes protected areas and the JRC 100-year flood zone; forest, river proximity and the 500-year flood are flags",
            "costs and thresholds are scenario inputs, not measurements",
            "2,000,000 MAD per primary school (capital cost only) [ASSUMPTION]",
            "School equity group is primary-age need ∩ school EARI",
            "30 min winter primary-school time is the policy threshold",
            "school demand is the HCP 7-12 population, allocated from commune to douar by under-15 share",
        ],
        "caveats": [
            "desk validation only; no field visits or interviews",
            "M1 is a GIS surrogate, not ground truth; medium-confidence geolocation is not decision-grade",
            f"{int(v['lat'].isna().sum())} {province} douars ({int(v.loc[v['lat'].isna(), 'population'].sum()):,} people) have no coordinates and keep blank access/EARI/ABI fields; they are counted, not imputed",
            "protected areas and the JRC 100-year flood zone are excluded for new sites; "
            "the 500-year flood, forest and river proximity are flags",
            "no legal land-tenure or forest-domain layer; forest and river proximity are OSM proxies",
            "no staffing, bed or classroom capacity constraint",
            "selected sites are options under a stated scenario, not a fixed recommendation",
            "the site×douar matrix is validated against Stage 05, not against field observations",
            "the matrix is tier-agnostic; it is reused for schools but validated on health trips",
        ],
        "source_pipelines": {
            "access": "pipelines/05_access.py",
            "m1": "pipelines/07_m1.py",
            "desk_validation": "pipelines/08_desk_validation.py",
            "sites": "pipelines/09_sites.py",
            "suitability": "pipelines/10_m2_suitability.py",
            "optimizer": "pipelines/11_optimize.py",
            "sensitivity": "pipelines/12_sensitivity.py",
            "handoff": "pipelines/13_handoff.py",
            "school_siting": "pipelines/14_school_siting.py",
        },
    }
    if slug == "ouezzane":
        manifest["caveats"].append(
            "Ouezzane has only 20 / 509 located douars (3.9%); 489 douars remain unlocated and are excluded from access/EARI/ABI."
        )
    if slug == "al_hoceima":
        located_n = int(v["lat"].notna().sum())
        vuln_n = int(v.loc[v["lat"].notna(), "vulnerability_pct"].notna().sum())
        if vuln_n == 0:
            manifest["caveats"].append(
                "Al Hoceima has no vulnerability_pct in the HCP source; EARI, vulnerability quintiles and equity intersections remain undefined and are not imputed."
            )
        else:
            manifest["caveats"].append(
                f"Al Hoceima HCP attributes are populated for {vuln_n} / {located_n} located douars; "
                "the remaining located douars keep genuine NaN and are not imputed."
            )
    if school_plans is None:
        manifest["caveats"].append(
            "School siting was not produced: HCP 7-12 demand could not be allocated because share_under_15 is missing. No synthetic demand was created."
        )
    (handoff / "manifest.json").write_text(
        json.dumps(json_safe(manifest), indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )

    print(f"villages: {len(v)} rows, {len(v.columns)} columns")
    print(f"communes: {len(c)} rows, {len(c.columns)} columns")
    print(f"plans: {len(plans)} rows; sites: {len(sites)} rows")
    if school_plans is not None:
        print(f"school plans: {len(school_plans)} rows; school sites: {len(school_sites)} rows")
    print(f"missing M1 predictions: {int(v['m1_pred_winter_min'].isna().sum())}")
    print(f"wrote {handoff}")


if __name__ == "__main__":
    main()
