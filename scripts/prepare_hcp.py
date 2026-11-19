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

    # --- map 1: communes ---
    communes = gpd.read_file(INTERIM / "osm" / "tth_communes.gpkg")
    prov = communes.dissolve(by="province").reset_index()

    def short(name: str) -> str:
        for label in ["Al Hoceïma", "Chefchaouen", "Tétouan", "Larache",
                      "Ouezzane", "Tanger-Assilah", "Fahs-Anjra", "M'diq-Fnideq"]:
            if label.lower() in name.lower():
                return label.replace("Hoceïma", "Hoceima")
        return name

    fig, ax = plt.subplots(figsize=(14, 10))
    colors = plt.cm.tab20.colors
    for i, row in prov.iterrows():
        gpd.GeoSeries([row.geometry]).plot(
            ax=ax, color=colors[i % len(colors)], alpha=0.55, edgecolor="white", linewidth=0.8
        )
        pt = row.geometry.representative_point()
        label = short(row["province"])
        offsets = {"M'diq-Fnideq": (0.11, -0.02), "Fahs-Anjra": (-0.10, 0.03)}
        dx, dy = offsets.get(label, (0, 0))
        ax.text(pt.x + dx, pt.y + dy, label, fontsize=9, ha="center",
                color="#111827", weight="bold")
    communes.boundary.plot(ax=ax, color="white", linewidth=0.35)
    prov.boundary.plot(ax=ax, color="#111827", linewidth=1.1)
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title("Tanger-Tétouan-Al Hoceima — 146 communes (OSM admin_level=8)", fontsize=16, weight="bold")
    fig.text(0.01, 0.01, "Source: OpenStreetMap via Geofabrik, admin_level=8. Boundaries are indicative.",
             fontsize=8, color="#6B7280")
    plt.tight_layout()
    fig.savefig(OUT / "maps" / "tth_communes.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # --- map 2: facilities ---
    health = gpd.read_parquet(RAW / "facilities" / "health" / "hotosm_mar_health_facilities.parquet")
    edu = gpd.read_parquet(RAW / "facilities" / "education" / "hotosm_mar_education_facilities.parquet")
    health = health[health["adm1_name"] == "Tanger-Tétouan-Al Hoceima"]
    edu = edu[edu["adm1_name"] == "Tanger-Tétouan-Al Hoceima"]

    fig, ax = plt.subplots(figsize=(14, 10))
    communes.plot(ax=ax, color="#F3F4F6", edgecolor="white", linewidth=0.3)
    prov.boundary.plot(ax=ax, color="#111827", linewidth=1.0)
    edu.plot(ax=ax, color="#2563EB", markersize=6, alpha=0.55)
    health.plot(ax=ax, color="#DC2626", markersize=10, alpha=0.65)
    from matplotlib.lines import Line2D
    handles = [
        Line2D([0], [0], marker="o", linestyle="", markerfacecolor="#2563EB",
               markeredgecolor="none", markersize=6, label=f"Education ({len(edu)})"),
        Line2D([0], [0], marker="o", linestyle="", markerfacecolor="#DC2626",
               markeredgecolor="none", markersize=8, label=f"Health ({len(health)})"),
    ]
    ax.legend(handles=handles, loc="lower left", frameon=True, fontsize=10)
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title("TTH — OSM/HOT health and education points", fontsize=16, weight="bold")
    fig.text(0.01, 0.01, "Source: HOT/OSM exports (GeoParquet), filtered on adm1_name. Coverage is uneven.",
             fontsize=8, color="#6B7280")
    plt.tight_layout()
    fig.savefig(OUT / "maps" / "tth_facilities.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {OUT / 'maps' / 'tth_communes.png'}")
    print(f"wrote {OUT / 'maps' / 'tth_facilities.png'}")


if __name__ == "__main__":
    main()
