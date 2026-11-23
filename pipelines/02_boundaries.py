#!/usr/bin/env python3
"""Stage 02 — Commune Crosswalk and Administrative Boundaries.

Extracts all 146 communes in the Tanger-Tétouan-Al Hoceima (TTH) region from the
HCP RGPH 2024 datasets, matches French and Arabic names, maps rural/urban status,
crosswalks with OpenStreetMap admin_level=8 multipolygons, and generates
spatial layers and verification maps.

Outputs
-------
data/interim/tth_communes.csv
data/interim/osm/tth_communes.gpkg
data/interim/osm/tth_communes.geojson
data/interim/hcp_douars.csv (with commune_code and commune_fr)
output/maps/tth_communes.png
output/maps/tth_facilities.png
"""

from __future__ import annotations

import re
from pathlib import Path
import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import pandas as pd
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
OSM_DIR = INTERIM / "osm"
OUT = ROOT / "output"
MAPS = OUT / "maps"

PROVINCE_NORM = {
    "Préfecture de Tanger-Assilah": "Tanger-Assilah",
    "Préfecture de M'diq-Fnideq": "M'diq-Fnideq",
    "Province de Tétouan": "Tétouan",
    "Province de Fahs-Anjra": "Fahs-Anjra",
    "Province de Larache": "Larache",
    "Province d'Al Hoceima": "Al Hoceima",
    "Province de Chefchaouen": "Chefchaouen",
    "Province d'Ouezzane": "Ouezzane",
}

# Explicit overrides for the 6 transliteration discrepancies
MANUAL_OSM_OVERRIDES = {
    "15710301": "2563431",  # Ain Lahsan -> Aïn Lahcen
    "13310701": "2563446",  # Boujedyane -> Boujediane
    "10511311": "2440971",  # Chakrane -> Chakran
    "10510707": "2507406",  # Bni Bchir -> Beni Bechir
    "11510313": "2563397",  # Iounane -> Younane
    "11510605": "2563411",  # Bni Ahmed Cherqia -> Bni Ahmed Charqia
}


def clean_commune_name(raw: str) -> str:
    name = raw.strip()
    for prefix in ["Commune de ", "Commune d'", "Commune "]:
        if name.startswith(prefix):
            return name[len(prefix):].strip()
    return name


def norm_text(text: str) -> str:
    if not text or pd.isna(text):
        return ""
    s = str(text).lower()
    s = re.sub(r"[éèêë]", "e", s)
    s = re.sub(r"[àâä]", "a", s)
    s = re.sub(r"[ïî]", "i", s)
    s = re.sub(r"[ôö]", "o", s)
    s = re.sub(r"[ùûü]", "u", s)
    s = re.sub(r"[ç]", "c", s)
    s = re.sub(r"['\-\s_]+", " ", s)
    return s.strip()


def step1_extract_hcp_communes() -> pd.DataFrame:
    excel_path = RAW / "hcp" / "rgph2024_commune_indicators.xlsx"
    df_pop = pd.read_excel(excel_path, sheet_name="Population", skiprows=3)
    df_rural = pd.read_excel(excel_path, sheet_name="Population_Rurale", skiprows=3)

    code_col = df_pop.columns[0]
    name_col = df_pop.columns[1]
    pop_col = df_pop.columns[2]
    rural_pop_col = df_rural.columns[2]

    in_tth = False
    curr_prov = ""
    rows = []

    for idx, row in df_pop.iterrows():
        val = str(row[name_col]).strip()
        code = str(row[code_col]).strip()
        pop = pd.to_numeric(row[pop_col], errors="coerce")

        if "Région de Tanger-Tétouan-Al Hoceima" in val:
            in_tth = True
            continue
        if in_tth and val.startswith("Région"):
            break
        if in_tth:
            if "Province" in val or "Préfecture" in val:
                curr_prov = PROVINCE_NORM.get(val, val)
            if val.startswith("Commune"):
                r_pop = pd.to_numeric(df_rural.iloc[idx][rural_pop_col], errors="coerce")
                is_rural = (r_pop > 0)
                clean_name = clean_commune_name(val)
                rows.append({
                    "commune_code": code,
                    "commune_name_fr": clean_name,
                    "commune_full_fr": val,
                    "province_fr": curr_prov,
                    "population_2024": pop,
                    "rural_population_2024": r_pop if is_rural else 0,
                    "type": "rural" if is_rural else "urban",
                })

    return pd.DataFrame(rows)


def step2_crosswalk_osm(communes_df: pd.DataFrame) -> gpd.GeoDataFrame:
    pbf = RAW / "osm" / "morocco-latest.osm.pbf"
    bbox = (-6.5, 34.5, -3.8, 36.1)
    osm_gdf = gpd.read_file(pbf, layer="multipolygons", bbox=bbox, where="admin_level = '8'")

    osm_gdf["norm_name"] = osm_gdf["name"].apply(norm_text)
    osm_map = {str(r["osm_id"]): r for _, r in osm_gdf.iterrows()}

    matched_records = []
    used_osm_ids: set[str] = set()

    for _, comm in communes_df.iterrows():
        c_code = str(comm["commune_code"])
        c_fr = norm_text(comm["commune_name_fr"])
        raw_ar = comm.get("commune_name_ar")
        c_ar = "" if pd.isna(raw_ar) else str(raw_ar).strip()

        best_osm_id = MANUAL_OSM_OVERRIDES.get(c_code)
        best_score = 100 if best_osm_id else -1
        best_osm_name = osm_map[best_osm_id]["name"] if best_osm_id in osm_map else ""

        if not best_osm_id:
            for _, o_row in osm_gdf.iterrows():
                o_id = str(o_row["osm_id"])
                o_name = str(o_row["name"])
                o_norm = o_row["norm_name"]

                if c_ar and c_ar in o_name:
                    score = 100
                else:
                    score = fuzz.token_set_ratio(c_fr, o_norm)

                # Prefer exact whole-word match over partial token match, and unused IDs
                if c_fr == o_norm:
                    score += 5
                if o_id in used_osm_ids:
                    score -= 10

                if score > best_score:
                    best_score = score
                    best_osm_id = o_id
                    best_osm_name = o_name

        if best_osm_id:
            used_osm_ids.add(best_osm_id)

        matched_records.append({
            "commune_code": c_code,
            "commune_name_fr": comm["commune_name_fr"],
            "commune_name_ar": c_ar if c_ar else None,
            "province": comm["province_fr"],
            "population_2024": comm["population_2024"],
            "rural_population_2024": comm["rural_population_2024"],
            "commune_type": comm["type"],
            "osm_id": best_osm_id,
            "osm_name": best_osm_name,
            "match_score": best_score,
            "geometry": osm_map[best_osm_id]["geometry"] if best_osm_id in osm_map else None,
        })

    result_gdf = gpd.GeoDataFrame(matched_records, geometry="geometry", crs="EPSG:4326")
    dups = result_gdf[result_gdf.duplicated("osm_id", keep=False)]
    if not dups.empty:
        print(f"WARNING: {len(dups)} rows share duplicate osm_ids:")
        print(dups[["commune_code", "commune_name_fr", "province", "osm_id", "osm_name", "match_score"]].to_string())
    return result_gdf


def step3_generate_maps(communes_gdf: gpd.GeoDataFrame) -> None:
    MAPS.mkdir(parents=True, exist_ok=True)
    prov = communes_gdf.dissolve(by="province").reset_index()

    # Map 1: Communes
    fig, ax = plt.subplots(figsize=(14, 10))
    colors = plt.cm.tab20.colors
    for i, row in prov.iterrows():
        gpd.GeoSeries([row.geometry]).plot(
            ax=ax, color=colors[i % len(colors)], alpha=0.55, edgecolor="white", linewidth=0.8
        )
        pt = row.geometry.representative_point()
        label = row["province"]
        offsets = {"M'diq-Fnideq": (0.11, -0.02), "Fahs-Anjra": (-0.10, 0.03)}
        dx, dy = offsets.get(label, (0, 0))
        ax.text(pt.x + dx, pt.y + dy, label, fontsize=9, ha="center", color="#111827", weight="bold")

    communes_gdf.boundary.plot(ax=ax, color="white", linewidth=0.35)
    prov.boundary.plot(ax=ax, color="#111827", linewidth=1.1)
    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title("Tanger-Tétouan-Al Hoceima — 146 Communes (HCP 2024 & OSM)", fontsize=16, weight="bold")
    fig.text(0.01, 0.01, "Source: HCP RGPH 2024 & OpenStreetMap admin_level=8.", fontsize=8, color="#6B7280")
    plt.tight_layout()
    fig.savefig(MAPS / "tth_communes.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {MAPS / 'tth_communes.png'}")

    # Map 2: Facilities
    health_path = RAW / "facilities" / "health" / "hotosm_mar_health_facilities.parquet"
    edu_path = RAW / "facilities" / "education" / "hotosm_mar_education_facilities.parquet"
    if health_path.exists() and edu_path.exists():
        health = gpd.read_parquet(health_path)
        edu = gpd.read_parquet(edu_path)
        health = health[health["adm1_name"] == "Tanger-Tétouan-Al Hoceima"]
        edu = edu[edu["adm1_name"] == "Tanger-Tétouan-Al Hoceima"]

        fig, ax = plt.subplots(figsize=(14, 10))
        communes_gdf.plot(ax=ax, color="#F3F4F6", edgecolor="white", linewidth=0.3)
        prov.boundary.plot(ax=ax, color="#111827", linewidth=1.0)
        edu.plot(ax=ax, color="#2563EB", markersize=6, alpha=0.55)
        health.plot(ax=ax, color="#DC2626", markersize=10, alpha=0.65)
        handles = [
            Line2D([0], [0], marker="o", linestyle="", markerfacecolor="#2563EB",
                   markeredgecolor="none", markersize=6, label=f"Education ({len(edu)})"),
            Line2D([0], [0], marker="o", linestyle="", markerfacecolor="#DC2626",
                   markeredgecolor="none", markersize=8, label=f"Health ({len(health)})"),
        ]
        ax.legend(handles=handles, loc="lower left", frameon=True, fontsize=10)
        ax.set_aspect("equal")
        ax.set_axis_off()
        ax.set_title("TTH — OSM/HOT Health and Education Points", fontsize=16, weight="bold")
        fig.text(0.01, 0.01, "Source: HOT/OSM GeoParquet.", fontsize=8, color="#6B7280")
        plt.tight_layout()
        fig.savefig(MAPS / "tth_facilities.png", dpi=200, bbox_inches="tight")
        plt.close(fig)
        print(f"Wrote {MAPS / 'tth_facilities.png'}")


def main() -> None:
    INTERIM.mkdir(parents=True, exist_ok=True)
    OSM_DIR.mkdir(parents=True, exist_ok=True)

    print("Step 1: Extracting HCP communes...")
    communes_df = step1_extract_hcp_communes()

    # Enrich the douar table with the official commune code and French name.
    # The HCP douar code embeds the commune code: "1" + first 7 digits of the
    # zero-padded 13-digit douar code. Verified: 129/129 rural codes match.
    douars_path = INTERIM / "hcp_douars.csv"
    if douars_path.exists():
        douars = pd.read_csv(douars_path, dtype={"douar_code": str})
        douars["commune_code"] = "1" + douars["douar_code"].astype(str).str.zfill(13).str[:7]
        code_to_name = dict(zip(communes_df["commune_code"].astype(str), communes_df["commune_name_fr"]))
        douars["commune_fr"] = douars["commune_code"].map(code_to_name)
        douars.to_csv(douars_path, index=False, encoding="utf-8-sig")
        ar_map = douars.groupby("commune_code")["commune_ar"].first().to_dict()
        communes_df["commune_name_ar"] = communes_df["commune_code"].astype(str).map(ar_map)

    print("Step 2: Crosswalking with OSM multipolygons...")
    communes_gdf = step2_crosswalk_osm(communes_df)

    # Save outputs
    gpkg_path = OSM_DIR / "tth_communes.gpkg"
    geojson_path = OSM_DIR / "tth_communes.geojson"
    communes_gdf.to_file(gpkg_path, driver="GPKG")
    communes_gdf.to_file(geojson_path, driver="GeoJSON")
    print(f"Saved {len(communes_gdf)} communes to {gpkg_path} and {geojson_path}")

    # Save clean interim CSV
    csv_path = INTERIM / "tth_communes.csv"
    communes_gdf.drop(columns=["geometry"]).to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"Saved {csv_path}")

    print("Step 3: Generating verification maps...")
    step3_generate_maps(communes_gdf)
    print("Stage 02 complete!")


if __name__ == "__main__":
    main()
