#!/usr/bin/env python3
"""Verify the geoinfo handoff bundle against the local working copy.

Usage:
    .venv/bin/python scripts/verify_data_bundle.py
    .venv/bin/python scripts/verify_data_bundle.py --bundle /path/to/data

The bundle is expected to contain `raw/` and `interim/` folders produced by the
geo pipeline. The script checks the required files, schemas, row counts, key
metrics and raster grid, then compares them with the local `data/` copy.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = Path(os.getenv("RIFACCESS_BUNDLE", str(ROOT / "data")))
OUT = ROOT / "output" / "tables"
TARGET = "time_health_centre_winter_moderate_min"


def read_parquet(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def metrics(df: pd.DataFrame) -> dict:
    valid = df[df[TARGET].notna()].copy()
    pop = valid["population"].to_numpy(dtype=float)
    total = pop.sum()
    out = {
        "n": len(df),
        "n_located": int(len(valid)),
        "n_unlocated": int(len(df) - len(valid)),
        "population_total": int(df["population"].sum()),
        "population_located": int(total),
        "rai_classic_pct": 100 * np.sum(valid["rai_classic_flag"].to_numpy(dtype=float) * pop) / total,
        "rai_time_summer_pct": 100 * np.sum(valid["rai_time_summer_flag"].to_numpy(dtype=float) * pop) / total,
        "rai_time_winter_pct": 100 * np.sum(valid["rai_time_winter_moderate_flag"].to_numpy(dtype=float) * pop) / total,
    }
    out["isolation_gap_summer_pp"] = out["rai_classic_pct"] - out["rai_time_summer_pct"]
    out["isolation_gap_winter_pp"] = out["rai_classic_pct"] - out["rai_time_winter_pct"]
    for season in ("summer", "winter_moderate"):
        col = f"time_health_centre_{season}_min"
        out[f"pop_over_60_health_{season}"] = int(pop[valid[col].to_numpy() > 60].sum())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=str(DEFAULT_BUNDLE))
    args = ap.parse_args()
    B = Path(args.bundle)
    R = ROOT / "data"

    required = [
        "interim/osm/tth_communes.gpkg",
        "interim/douars_geolocated.parquet",
        "interim/douars_access_chefchaouen.parquet",
        "interim/facilities_tth.parquet",
        "interim/hcp_douars.csv",
        "interim/rasters/chefchaouen_dem_30m.tif",
        "raw/MANIFEST.csv",
    ]
    rows = []

    def add(check, expected, bundle, repo, status, note=""):
        rows.append({
            "check": check, "expected": expected, "bundle": bundle,
            "repo": repo, "status": status, "note": note,
        })

    for rel in required:
        b, r = B / rel, R / rel
        add(f"file:{rel}", "exists", b.exists(), r.exists(),
            "PASS" if b.exists() else "FAIL",
            "" if b.exists() else "missing in bundle")

    # Commune layer
    try:
        cb = gpd.read_file(B / "interim/osm/tth_communes.gpkg")
        cr = gpd.read_file(R / "interim/osm/tth_communes.gpkg")
        add("communes rows", 146, len(cb), len(cr), "PASS" if len(cb) == 146 else "FAIL")
        add("communes unique code", 146, cb["commune_code"].nunique(), cr["commune_code"].nunique(),
            "PASS" if cb["commune_code"].nunique() == 146 else "FAIL")
        add("communes CRS", "EPSG:4326", str(cb.crs), str(cr.crs),
            "PASS" if str(cb.crs) == "EPSG:4326" else "FAIL")
    except Exception as exc:  # noqa: BLE001
        add("communes readable", "yes", "no", "yes", "FAIL", str(exc))

    # Douar geolocation
    try:
        gb = read_parquet(B / "interim/douars_geolocated.parquet")
        gr = read_parquet(R / "interim/douars_geolocated.parquet")
        add("douars rows", 3017, len(gb), len(gr), "PASS" if len(gb) == 3017 else "FAIL")
        counts = gb["confidence"].value_counts().to_dict()
        add("confidence tiers", "high/medium/unlocated", str(counts), str(gr["confidence"].value_counts().to_dict()),
            "PASS" if set(counts) == {"high", "medium", "unlocated"} else "FAIL")
        add("confidence distribution", str(gr["confidence"].value_counts().to_dict()),
            str(counts), str(gr["confidence"].value_counts().to_dict()),
            "PASS" if counts == gr["confidence"].value_counts().to_dict() else "WARN")
    except Exception as exc:  # noqa: BLE001
        add("douars readable", "yes", "no", "yes", "FAIL", str(exc))

    # Access table
    try:
        ab = read_parquet(B / "interim/douars_access_chefchaouen.parquet")
        ar = read_parquet(R / "interim/douars_access_chefchaouen.parquet")
        add("access rows", 792, len(ab), len(ar), "PASS" if len(ab) == 792 else "FAIL")
        add("access columns", len(ar.columns), len(ab.columns), len(ar.columns),
            "PASS" if set(ab.columns) == set(ar.columns) else "FAIL")
        add("access target present", TARGET, TARGET in ab.columns, TARGET in ar.columns,
            "PASS" if TARGET in ab.columns else "FAIL")
        mb, mr = metrics(ab), metrics(ar)
        for key in ("n_located", "n_unlocated", "population_located", "population_total",
                    "rai_classic_pct", "rai_time_summer_pct", "rai_time_winter_pct",
                    "isolation_gap_summer_pp", "isolation_gap_winter_pp",
                    "pop_over_60_health_summer", "pop_over_60_health_winter_moderate"):
            add(f"metric:{key}", round(mr[key], 1), round(mb[key], 1), round(mr[key], 1),
                "PASS" if abs(float(mb[key]) - float(mr[key])) < 0.1 else "WARN")
    except Exception as exc:  # noqa: BLE001
        add("access readable", "yes", "no", "yes", "FAIL", str(exc))

    # Facility inventory
    try:
        fb = read_parquet(B / "interim/facilities_tth.parquet")
        fr = read_parquet(R / "interim/facilities_tth.parquet")
        add("facilities rows", 1502, len(fb), len(fr),
            "PASS" if len(fb) == 1502 and len(fr) == 1502 else "WARN")
        add("facility types", "4 types", str(fb["type"].value_counts().to_dict()),
            str(fr["type"].value_counts().to_dict()),
            "PASS" if fb["type"].value_counts().to_dict() == fr["type"].value_counts().to_dict() else "FAIL",
            "Exact type counts must match; a difference means a stale inventory")
    except Exception as exc:  # noqa: BLE001
        add("facilities readable", "yes", "no", "yes", "FAIL", str(exc))

    # HCP douar table
    try:
        hb = pd.read_csv(B / "interim/hcp_douars.csv", dtype={"douar_code": str})
        hr = pd.read_csv(R / "interim/hcp_douars.csv", dtype={"douar_code": str})
        add("hcp douars rows", 3017, len(hb), len(hr), "PASS" if len(hb) == 3017 else "FAIL")
        add("hcp commune_code/fr", "present", f"{'commune_code' in hb.columns}/{'commune_fr' in hb.columns}",
            f"{'commune_code' in hr.columns}/{'commune_fr' in hr.columns}",
            "PASS" if {"commune_code", "commune_fr"}.issubset(hb.columns) else "FAIL")
        hb2 = hb.set_index("douar_code")
        hr2 = hr.set_index("douar_code")
        common = hb2.index.intersection(hr2.index)
        mismatch = int((hb2.loc[common, "commune_code"].astype(str) != hr2.loc[common, "commune_code"].astype(str)).sum())
        add("hcp code mapping", 0, mismatch, 0, "PASS" if mismatch == 0 else "FAIL")
    except Exception as exc:  # noqa: BLE001
        add("hcp readable", "yes", "no", "yes", "FAIL", str(exc))

    # Raster
    try:
        with rasterio.open(B / "interim/rasters/chefchaouen_dem_30m.tif") as src:
            add("raster CRS", "EPSG:32630", str(src.crs), "EPSG:32630",
                "PASS" if str(src.crs) == "EPSG:32630" else "FAIL")
            add("raster resolution", "30 m", str(src.res), "30 m",
                "PASS" if tuple(round(x, 3) for x in src.res) == (30.0, 30.0) else "FAIL")
            add("raster shape", "2802x3607", f"{src.height}x{src.width}", "2802x3607",
                "PASS" if (src.height, src.width) == (2802, 3607) else "WARN")
    except Exception as exc:  # noqa: BLE001
        add("raster readable", "yes", "no", "yes", "FAIL", str(exc))

    # Manifest
    try:
        mb = pd.read_csv(B / "raw/MANIFEST.csv")
        mr = pd.read_csv(R / "raw/MANIFEST.csv")
        add("manifest rows", len(mr), len(mb), len(mr),
            "PASS" if len(mb) == len(mr) else "FAIL")
        add("manifest keys", "same", len(set(mb.key) ^ set(mr.key)), 0,
            "PASS" if set(mb.key) == set(mr.key) else "FAIL")
    except Exception as exc:  # noqa: BLE001
        add("manifest readable", "yes", "no", "yes", "FAIL", str(exc))

    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "data_bundle_verification.csv", index=False, encoding="utf-8-sig")

    print(f"Bundle: {B}")
    print(f"Checks: {len(df)} | PASS: {(df.status == 'PASS').sum()} | WARN: {(df.status == 'WARN').sum()} | FAIL: {(df.status == 'FAIL').sum()}")
    print("\nNon-PASS checks:")
    print(df[df.status != "PASS"].to_string(index=False))
    print(f"\nwrote {OUT / 'data_bundle_verification.csv'}")
    return 0 if (df.status == "FAIL").sum() == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
