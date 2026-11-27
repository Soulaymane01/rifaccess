#!/usr/bin/env python3
"""Build the first clean douar table, a province summary and two verification maps.

Inputs
------
data/raw/hcp/douars_tta_rgph2024.xlsx
data/interim/osm/tth_communes.gpkg
data/raw/facilities/health/hotosm_mar_health_facilities.parquet
data/raw/facilities/education/hotosm_mar_education_facilities.parquet

Outputs
-------
data/interim/hcp_douars.csv
output/tables/hcp_douars_by_province.csv
output/maps/tth_communes.png
output/maps/tth_facilities.png
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
OUT = ROOT / "output"

PROVINCE_FR = {
    "شفشاون": "Chefchaouen",
    "الحسيمة": "Al Hoceima",
    "وزان": "Ouezzane",
    "العرائش": "Larache",
    "تطوان": "Tétouan",
    "طنجة - أصيلة": "Tanger-Assilah",
    "فحص - انجرة": "Fahs-Anjra",
    "المضيق - الفنيدق": "M'diq-Fnideq",
}

POP_COLS = {
    0: "douar_code",
    1: "region_ar",
    2: "province_ar",
    3: "cercle_ar",
    4: "commune_ar",
    5: "fraction_ar",
    6: "douar_ar",
    7: "douar_type_ar",
    8: "households",
    9: "population",
    12: "share_male",
    13: "share_female",
    14: "share_under_15",
    15: "share_15_59",
    16: "share_60_plus",
    17: "civil_registration",
    18: "pop_15_plus",
}

HH_COLS = {
    0: "douar_code",
    10: "housing_villa",
    11: "housing_apartment",
    12: "housing_traditional",
    13: "housing_modern",
    14: "housing_sommaire",
    15: "housing_rural_hard",
    16: "housing_rural_pise",
    17: "housing_other",
    18: "dist_paved_road_km",
    19: "dist_carrossable_road_km",
    20: "dist_primary_school_km",
    21: "dist_college_km",
    22: "dist_lycee_km",
    23: "dist_health_centre_hospital_km",
}


def read_sheet(path: Path, sheet: int, cols: dict[int, str]) -> pd.DataFrame:
    df = pd.read_excel(path, sheet_name=sheet, header=None, skiprows=4)
    df = df[pd.to_numeric(df[0], errors="coerce").notna()].copy()
    df[0] = pd.to_numeric(df[0], errors="coerce").astype("int64")
    df = df[list(cols)].rename(columns=cols)
    return df


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "interim").mkdir(parents=True, exist_ok=True)

    path = RAW / "hcp" / "douars_tta_rgph2024.xlsx"
    pop = read_sheet(path, 0, POP_COLS)
    hh = read_sheet(path, 1, HH_COLS)
    df = pop.merge(hh, on="douar_code", how="left", validate="one_to_one")

    df["province_fr"] = df["province_ar"].astype(str).str.strip().map(PROVINCE_FR)
    df["region_fr"] = "Tanger-Tétouan-Al Hoceima"

    numeric = [
        "households", "population", "share_male", "share_female",
        "share_under_15", "share_15_59", "share_60_plus",
        "civil_registration", "pop_15_plus",
        "housing_villa", "housing_apartment", "housing_traditional",
        "housing_modern", "housing_sommaire", "housing_rural_hard",
        "housing_rural_pise", "housing_other",
        "dist_paved_road_km", "dist_carrossable_road_km",
        "dist_primary_school_km", "dist_college_km",
        "dist_lycee_km", "dist_health_centre_hospital_km",
    ]
    for col in numeric:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    ordered = [
        "douar_code", "region_fr", "province_fr", "commune_ar", "fraction_ar",
        "douar_ar", "douar_type_ar", "households", "population",
        "share_under_15", "share_15_59", "share_60_plus",
        "share_male", "share_female", "civil_registration", "pop_15_plus",
        "dist_paved_road_km", "dist_carrossable_road_km",
        "dist_primary_school_km", "dist_college_km",
        "dist_lycee_km", "dist_health_centre_hospital_km",
    ]
    df = df[ordered]
    df.to_csv(INTERIM / "hcp_douars.csv", index=False, encoding="utf-8-sig")

    summary = (
        df.groupby("province_fr", dropna=False)
        .agg(
            douars=("douar_code", "count"),
            population=("population", "sum"),
            households=("households", "sum"),
            median_paved_road_km=("dist_paved_road_km", "median"),
            median_health_km=("dist_health_centre_hospital_km", "median"),
            p90_health_km=("dist_health_centre_hospital_km", lambda s: s.quantile(0.9)),
        )
        .reset_index()
        .sort_values("douars", ascending=False)
    )
    summary.to_csv(OUT / "tables" / "hcp_douars_by_province.csv", index=False, encoding="utf-8-sig")

    print(f"douars: {len(df)}")
    print(f"provinces: {df['province_fr'].nunique()}")
    print(f"population: {int(df['population'].sum()):,}")
    print(summary.to_string(index=False))
    print(f"\nwrote {INTERIM / 'hcp_douars.csv'}")
    print(f"wrote {OUT / 'tables' / 'hcp_douars_by_province.csv'}")

    # --- maps (delegate to Stage 02 reusable cartography engine, PNG 300 dpi + SVG) ---
    import importlib.util

    communes = gpd.read_file(INTERIM / "osm" / "tth_communes.gpkg")
    spec = importlib.util.spec_from_file_location("boundaries02", ROOT / "pipelines" / "02_boundaries.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not locate pipelines/02_boundaries.py")
    boundaries02 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(boundaries02)
    boundaries02.step3_generate_maps(communes)


if __name__ == "__main__":
    main()
