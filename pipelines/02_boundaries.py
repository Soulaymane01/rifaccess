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

import os
import re
import sys
from pathlib import Path

os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import pandas as pd
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.cartography import (
    DEFAULT_FIGSIZE,
    OKABE_ITO,
    discrete_cmap_and_norm,
    draw_base_context,
    ensure_crs,
    place_labels_no_overlap,
    render_project_map,
)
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
    # Remove legacy maps before regenerating clean bilingual/French outputs
    for legacy in (MAPS / "tth_communes.png", MAPS / "tth_communes.svg", MAPS / "tth_facilities.png", MAPS / "tth_facilities.svg"):
        if legacy.exists():
            legacy.unlink()

    # Map 1: Communes & provinces de la région TTH
    def draw_communes_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
        prov_names = sorted(provinces_m["province"].astype(str).unique())
        color_map = {p: OKABE_ITO[i % len(OKABE_ITO)] for i, p in enumerate(prov_names)}
        handles = []
        for p in prov_names:
            sub = communes_m[communes_m["province"] == p]
            sub.plot(ax=ax, color=color_map[p], alpha=0.55, edgecolor="none", zorder=1.5)
            handles.append(Patch(facecolor=color_map[p], alpha=0.65, edgecolor="#111827", linewidth=0.5, label=f"{p} ({len(sub)})"))
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        offsets = {"M'diq-Fnideq": (10000.0, -3000.0), "Fahs-Anjra": (-9000.0, 4500.0)}
        place_labels_no_overlap(ax, provinces_m, "province", fontsize=8.5, bold=True, offsets_m=offsets, min_dist_m=12000.0)
        ax.legend(
            handles=handles,
            title="Provinces (nb de communes)",
            title_fontsize=9.5,
            fontsize=8.5,
            loc="lower left",
            frameon=True,
            facecolor="white",
            edgecolor="#D1D5DB",
            framealpha=0.92,
        )

    render_project_map(
        communes_gdf=communes_gdf,
        title="Découpage administratif : 146 communes et 8 provinces en région TTH",
        subtitle="Limites communales (admin_level=8), réseau routier principal et relief ombré",
        sources_text="HCP RGPH 2024 ; OpenStreetMap ; Copernicus DEM GLO-30",
        out_stem=MAPS / "tth_communes",
        panel_draw_fns=[draw_communes_panel],
        figsize=DEFAULT_FIGSIZE,
    )
    print(f"Wrote {MAPS / 'tth_communes.png'} & .svg")

    # Map 2: Facilities (aggregated by commune when > 1000 points for readability)
    health_path = RAW / "facilities" / "health" / "hotosm_mar_health_facilities.parquet"
    edu_path = RAW / "facilities" / "education" / "hotosm_mar_education_facilities.parquet"
    if health_path.exists() and edu_path.exists():
        health = ensure_crs(gpd.read_parquet(health_path).rename_geometry("geometry"))
        edu = ensure_crs(gpd.read_parquet(edu_path).rename_geometry("geometry"))
        comm_m = ensure_crs(communes_gdf)
        h_in = gpd.sjoin(health[health["adm1_name"] == "Tanger-Tétouan-Al Hoceima"][["geometry"]], comm_m[["commune_code", "geometry"]], how="inner", predicate="within")
        e_in = gpd.sjoin(edu[edu["adm1_name"] == "Tanger-Tétouan-Al Hoceima"][["geometry"]], comm_m[["commune_code", "geometry"]], how="inner", predicate="within")
        total_pts = len(h_in) + len(e_in)

        h_cnt = h_in.groupby("commune_code").size()
        e_cnt = e_in.groupby("commune_code").size()
        comm_fac = comm_m.copy()
        comm_fac["n_fac"] = comm_fac["commune_code"].map(h_cnt).fillna(0) + comm_fac["commune_code"].map(e_cnt).fillna(0)

        bins = [0, 1, 5, 15, 30, max(float(comm_fac["n_fac"].max()) + 1.0, 31.0)]
        labels_cls = ["0 établissement", "1 – 4", "5 – 14", "15 – 29", "30 et plus"]
        cmap, norm = discrete_cmap_and_norm("YlGnBu", bins)

        def draw_fac_panel(ax, communes_m, provinces_m, roads_m, hillshade):
            comm_p = ensure_crs(comm_fac)
            draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
            comm_p.plot(column="n_fac", ax=ax, cmap=cmap, norm=norm, alpha=0.80, edgecolor="none", zorder=1.5)
            draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
            # Plot health points (< 1000) as small crisp overlay if readable, otherwise pure commune density
            if len(h_in) < 1000:
                pts_h = ensure_crs(h_in)
                pts_h_pt = pts_h.geometry.representative_point()
                ax.scatter(pts_h_pt.x, pts_h_pt.y, c="#D55E00", s=12, edgecolors="white", linewidths=0.35, zorder=6, label=f"Santé OSM ({len(pts_h)})")
            place_labels_no_overlap(ax, provinces_m, "province", fontsize=8.5, bold=True, offsets_m={"M'diq-Fnideq": (10000.0, -3000.0), "Fahs-Anjra": (-9000.0, 4500.0)}, min_dist_m=12000.0)

            handles = []
            for i in range(len(bins) - 1):
                lo, hi = bins[i], bins[i + 1]
                cnt = int(((comm_p["n_fac"] >= lo) & (comm_p["n_fac"] < hi)).sum())
                handles.append(Patch(facecolor=cmap(i), edgecolor="#4B5563", linewidth=0.5, label=f"{labels_cls[i]} ({cnt} comm.)"))
            if len(h_in) < 1000:
                handles.append(Line2D([0], [0], marker="o", linestyle="", markerfacecolor="#D55E00", markeredgecolor="white", markersize=6, label=f"Points santé OSM ({len(h_in)})"))
            ax.legend(
                handles=handles,
                title="Établissements / commune (nb)",
                title_fontsize=9.5,
                fontsize=8.5,
                loc="lower left",
                frameon=True,
                facecolor="white",
                edgecolor="#D1D5DB",
                framealpha=0.92,
            )

        render_project_map(
            communes_gdf=communes_gdf,
            title=f"Concentration communale des {total_pts} établissements cartographiés dans OSM/HOT",
            subtitle=f"Agrégation communale (> 1 000 points : {len(e_in)} éducation + {len(h_in)} santé, unité : nb/commune)",
            sources_text="HOT / OpenStreetMap ; HCP RGPH 2024 ; Copernicus DEM GLO-30",
            out_stem=MAPS / "tth_facilities",
            panel_draw_fns=[draw_fac_panel],
            figsize=DEFAULT_FIGSIZE,
        )
        print(f"Wrote {MAPS / 'tth_facilities.png'} & .svg")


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
