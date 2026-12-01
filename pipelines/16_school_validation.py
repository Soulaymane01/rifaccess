#!/usr/bin/env python3
"""Stage 16 — desk validation of official-school travel times for a province.

Compares the official 151-school access times with HCP's self-reported average
distance to the nearest primary school. This is a **desk validation**, not
ground truth: HCP distances are reported, not routed, and the two measures are
not the same quantity.

Outputs
-------
output/tables/school_access_validation.csv
output/tables/school_access_validation_summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.codes import normalize_douar_code  # noqa: E402
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR  # noqa: E402
from rifaccess.scaling import province_slug, scoped_name  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default="Chefchaouen")
    args = ap.parse_args()
    province = args.province
    slug = province_slug(province)

    demand = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    demand["douar_code"] = normalize_douar_code(demand["douar_code"])
    official = pd.read_parquet(
        INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet"
    )
    schools = pd.read_csv(
        INTERIM_DIR / f"primary_schools_official_{slug}.csv", dtype={"school_id": str}
    )
    in_province_schools = set(schools["school_id"].astype(str))
    official["douar_code"] = normalize_douar_code(official["douar_code"])

    df = demand[["douar_code", "confidence", "dist_primary_school_km"]].merge(
        official[
            [
                "douar_code",
                "time_primary_school_winter_moderate_min",
                "nearest_primary_school_id",
            ]
        ],
        on="douar_code",
        how="inner",
        validate="one_to_one",
    )
    df = df.rename(columns={
        "dist_primary_school_km": "hcp_distance_km",
        "time_primary_school_winter_moderate_min": "official_time_min",
    })
    df["outside_province_school"] = ~df["nearest_primary_school_id"].astype(str).isin(in_province_schools)
    df = df.dropna(subset=["hcp_distance_km", "official_time_min"])

    rows = []
    groups = [("all", df)]
    for tier in ("high", "medium", "low"):
        groups.append((tier, df[df["confidence"].astype(str).str.lower() == tier]))
    groups.append(("nearest_official", df[~df["outside_province_school"]]))
    groups.append(("nearest_outside", df[df["outside_province_school"]]))

    for name, g in groups:
        if len(g) < 3:
            continue
        rho = spearmanr(g["hcp_distance_km"], g["official_time_min"]).statistic
        r = pearsonr(g["hcp_distance_km"], g["official_time_min"]).statistic
        rows.append({
            "group": name,
            "n": int(len(g)),
            "spearman": round(float(rho), 4),
            "pearson": round(float(r), 4),
            "hcp_distance_median_km": round(float(g["hcp_distance_km"].median()), 3),
            "official_time_median_min": round(float(g["official_time_min"].median()), 2),
            "official_time_p90_min": round(float(g["official_time_min"].quantile(0.9)), 2),
        })

    columns = [
        "group", "n", "spearman", "pearson", "hcp_distance_median_km",
        "official_time_median_min", "official_time_p90_min",
    ]
    out = pd.DataFrame(rows, columns=columns)
    table_name = scoped_name("school_access_validation", slug)
    table_path = OUTPUT_DIR / "tables" / f"{table_name}.csv"
    out.to_csv(table_path, index=False, encoding="utf-8-sig")

    summary_name = scoped_name("school_access_validation_summary", slug)
    if out.empty or not (out["group"] == "all").any():
        summary = {
            "n": 0,
            "skipped": True,
            "reason": (
                f"{province}: HCP self-reported primary-school distance is missing "
                "for all located douars; school access validation is unavailable. "
                "No distance or time was imputed."
            ),
            "groups": [],
        }
        (OUTPUT_DIR / "tables" / f"{summary_name}.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        print(f"WARNING: {summary['reason']}")
        print(f"\nwrote {table_path}")
        print(f"wrote {OUTPUT_DIR / 'tables' / f'{summary_name}.json'}")
        return

    all_row = out[out["group"] == "all"].iloc[0].to_dict()
    summary = {
        "n": int(all_row["n"]),
        "spearman_all": float(all_row["spearman"]),
        "pearson_all": float(all_row["pearson"]),
        "groups": out.to_dict(orient="records"),
        "note": (
            "HCP distance is self-reported average distance in km; the official "
            "time is a routed winter time in minutes. They are different "
            "quantities, so a moderate correlation is expected. This validates "
            "direction, not absolute accuracy."
        ),
    }
    (OUTPUT_DIR / "tables" / f"{summary_name}.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    print(out.to_string(index=False))
    print(f"\nwrote {table_path}")
    print(f"wrote {OUTPUT_DIR / 'tables' / f'{summary_name}.json'}")


if __name__ == "__main__":
    main()
