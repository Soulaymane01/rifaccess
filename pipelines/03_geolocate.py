#!/usr/bin/env python3
"""Stage 03 — Douar Geolocation with Confidence Tiers.

Places the 3,017 HCP douars using OpenStreetMap place nodes (hamlet, village,
isolated_dwelling) constrained within their official commune boundary polygon.
Assigns confidence tiers (high, medium, low) and writes geolocated datasets.

Inputs
------
data/interim/hcp_douars.csv
data/interim/osm/tth_communes.gpkg
data/raw/osm/morocco-latest.osm.pbf

Outputs
-------
data/interim/douars_geolocated.geojson
data/interim/douars_geolocated.parquet
output/tables/douar_geolocation_summary.csv
output/maps/pilot_chefchaouen_douars.png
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
import pandas as pd
from rapidfuzz import fuzz
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.cartography import (
    DEFAULT_FIGSIZE,
    draw_base_context,
    ensure_crs,
    place_labels_no_overlap,
    render_project_map,
)

RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
OUT = ROOT / "output"
TABLES = OUT / "tables"
MAPS = OUT / "maps"


def norm_ar(text: str) -> str:
    """Normalize Arabic text for resilient matching."""
    if not text or pd.isna(text):
        return ""
    s = str(text).strip()
    # Remove tashkeel / diacritics
    s = re.sub(r"[\u064B-\u065F\u0670]", "", s)
    # Normalize Alef forms
    s = re.sub(r"[إأآٱ]", "ا", s)
    # Normalize Ya / Alef Maqsura
    s = re.sub(r"[ىي]", "ي", s)
    # Normalize Ta Marbuta / Ha
    s = re.sub(r"ة", "ه", s)
    # Remove common prefixes like 'دوار '
    s = re.sub(r"^دوار\s+", "", s)
    return s.strip()


def norm_fr(text: str) -> str:
    """Normalize French text."""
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


def load_osm_places(communes_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    pbf = RAW / "osm" / "morocco-latest.osm.pbf"
    bbox = (-6.5, 34.5, -3.8, 36.1)
    places = gpd.read_file(pbf, layer="points", bbox=bbox, where="place IS NOT NULL")

    # Filter to relevant settlement place types
    target_places = {"hamlet", "village", "isolated_dwelling", "locality", "neighbourhood"}
    places = places[places["place"].isin(target_places)].copy()

    # Spatial join: assign each place node to its commune polygon
    places_in_communes = gpd.sjoin(
        places,
        communes_gdf[["commune_code", "commune_name_fr", "province", "geometry"]],
        how="inner",
        predicate="within",
    )
    places_in_communes["norm_ar_name"] = places_in_communes["name"].apply(norm_ar)
    places_in_communes["norm_fr_name"] = places_in_communes["name"].apply(norm_fr)
    return places_in_communes


def load_tanger_assilah_official_xy() -> dict[str, tuple[float, float]]:
    """Load official HCP XY coordinates strictly for Tanger-Assilah province only.

    Never generalizes these coordinates to any other province.
    """
    xy_path = RAW / "data_supp" / "XY_Douars_Tanger Assilah (2) (1).xlsx"
    if not xy_path.exists():
        return {}
    df = pd.read_excel(xy_path)
    code_col = df.columns[0]
    prov_col = df.columns[2]
    # Strictly restrict to Tanger-Assilah rows
    ta_mask = df[prov_col].astype(str).str.contains("طنجة", na=False) | df[prov_col].astype(str).str.contains("Tanger", case=False, na=False)
    df = df[ta_mask].copy()
    lookup: dict[str, tuple[float, float]] = {}
    for _, r in df.iterrows():
        code = str(r[code_col]).strip().zfill(13)
        x = float(r["X_WGS84"])
        y = float(r["Y_WGS84"])
        if np.isfinite(x) and np.isfinite(y):
            lookup[code] = (x, y)
    return lookup


def geolocate_douars(douars_df: pd.DataFrame, communes_gdf: gpd.GeoDataFrame, osm_places: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    official_ta_xy = load_tanger_assilah_official_xy()
    if official_ta_xy:
        print(f"Loaded {len(official_ta_xy)} official HCP XY coordinates (strictly Tanger-Assilah).")

    geolocated_rows = []

    # Group by commune for strict spatial boundary constraints
    for c_code, c_douars in douars_df.groupby("commune_code"):
        c_code_str = str(c_code)
        c_places = osm_places[osm_places["commune_code"] == c_code_str]

        used_osm_ids = set()

        for _, d_row in c_douars.iterrows():
            d_code = str(d_row["douar_code"]).strip().zfill(13)
            prov_fr = str(d_row["province_fr"])
            d_ar = norm_ar(d_row["douar_ar"])
            d_frac_ar = norm_ar(d_row.get("fraction_ar", ""))

            # Priority 0: Official HCP coordinates (strictly restricted to Tanger-Assilah)
            if "tanger" in prov_fr.lower() and d_code in official_ta_xy:
                ox, oy = official_ta_xy[d_code]
                pt = Point(ox, oy)
                confidence = "high"
                confidence_score = 1.0
                best_method = "hcp_official_xy"
                matched_name = str(d_row["douar_ar"])
                matched_id = None
            else:
                best_match = None
                best_score = -1
                best_method = ""
                best_pt = None

                # 1. Match against OSM place nodes inside this commune
                if len(c_places) > 0:
                    for _, p_row in c_places.iterrows():
                        p_id = str(p_row["osm_id"])
                        p_name_ar = p_row["norm_ar_name"]
                        p_geom = p_row["geometry"]

                        score = 0
                        method = ""

                        # Arabic exact match
                        if d_ar and p_name_ar and d_ar == p_name_ar:
                            score = 100
                            method = "osm_exact_ar"
                        # Arabic substring match
                        elif d_ar and p_name_ar and (d_ar in p_name_ar or p_name_ar in d_ar):
                            score = 90
                            method = "osm_substring_ar"
                        # Fraction match if douar name didn't match directly
                        elif d_frac_ar and p_name_ar and (d_frac_ar in p_name_ar):
                            score = 75
                            method = "osm_fraction_ar"
                        else:
                            fuzz_score = fuzz.ratio(d_ar, p_name_ar) if d_ar and p_name_ar else 0
                            if fuzz_score >= 80:
                                score = fuzz_score
                                method = "osm_fuzzy_ar"

                        if p_id in used_osm_ids:
                            score -= 5

                        if score > best_score:
                            best_score = score
                            best_match = p_row
                            best_method = method
                            best_pt = p_geom

                # Assign confidence tiers — NO synthetic fallback when unlocated
                if best_score >= 85 and best_pt is not None:
                    confidence = "high"
                    confidence_score = float(best_score / 100.0)
                    used_osm_ids.add(str(best_match["osm_id"]))
                    matched_name = best_match["name"]
                    matched_id = best_match["osm_id"]
                    pt = best_pt
                elif best_score >= 60 and best_pt is not None:
                    confidence = "medium"
                    confidence_score = float(best_score / 100.0)
                    used_osm_ids.add(str(best_match["osm_id"]))
                    matched_name = best_match["name"]
                    matched_id = best_match["osm_id"]
                    pt = best_pt
                else:
                    confidence = "unlocated"
                    confidence_score = 0.0
                    best_method = "unlocated"
                    matched_name = None
                    matched_id = None
                    pt = None

            geolocated_rows.append({
                "douar_code": d_code,
                "douar_ar": d_row["douar_ar"],
                "commune_code": c_code_str,
                "commune_fr": d_row["commune_fr"],
                "commune_ar": d_row["commune_ar"],
                "province_fr": d_row["province_fr"],
                "fraction_ar": d_row.get("fraction_ar"),
                "population": d_row["population"],
                "households": d_row["households"],
                "dist_paved_road_km": d_row.get("dist_paved_road_km"),
                "dist_health_centre_km": d_row.get("dist_health_centre_hospital_km"),
                "confidence": confidence,
                "confidence_score": confidence_score,
                "geolocation_method": best_method,
                "matched_osm_id": matched_id,
                "matched_osm_name": matched_name,
                "lat": pt.y if pt is not None else np.nan,
                "lon": pt.x if pt is not None else np.nan,
                "geometry": pt,
            })

    result_gdf = gpd.GeoDataFrame(geolocated_rows, geometry="geometry", crs="EPSG:4326")
    return result_gdf


def generate_pilot_map(douars_gdf: gpd.GeoDataFrame, communes_gdf: gpd.GeoDataFrame) -> None:
    MAPS.mkdir(parents=True, exist_ok=True)
    for legacy in (MAPS / "pilot_chefchaouen_douars.png", MAPS / "pilot_chefchaouen_douars.svg"):
        if legacy.exists():
            legacy.unlink()

    che_communes = communes_gdf[communes_gdf["province"] == "Chefchaouen"].copy()
    che_douars = douars_gdf[douars_gdf["province_fr"] == "Chefchaouen"].copy()
    che_located = ensure_crs(che_douars[che_douars.geometry.notna()].copy())
    n_unlocated = int(che_douars.geometry.isna().sum())

    high = che_located[che_located["confidence"] == "high"]
    med = che_located[che_located["confidence"] == "medium"]

    def draw_douars_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, commune_fill="#F9FAFB")
        ax.scatter(
            med.geometry.x,
            med.geometry.y,
            c="#E69F00",
            s=18,
            alpha=0.85,
            edgecolors="#111827",
            linewidths=0.35,
            zorder=6,
            label=f"Confiance moyenne — flou OSM ({len(med)})",
        )
        ax.scatter(
            high.geometry.x,
            high.geometry.y,
            c="#0072B2",
            s=22,
            alpha=0.90,
            edgecolors="white",
            linewidths=0.35,
            zorder=7,
            label=f"Confiance élevée — correspondance OSM ({len(high)})",
        )
        place_labels_no_overlap(
            ax,
            communes_m,
            "commune_name_fr",
            fontsize=7.5,
            bold=False,
            min_dist_m=11000.0,
        )
        ax.legend(
            title=f"Localisation réelle (non localisés exclus : {n_unlocated})",
            title_fontsize=9.0,
            fontsize=8.5,
            loc="lower left",
            frameon=True,
            facecolor="white",
            edgecolor="#D1D5DB",
            framealpha=0.92,
        )

    render_project_map(
        communes_gdf=che_communes,
        title=f"Chefchaouen : {len(che_located)}/{len(che_douars)} douars localisés sur sources OSM réelles",
        subtitle=f"Qualification par niveau de confiance (élevée : {len(high)}, moyenne : {len(med)}) — {n_unlocated} non localisés sans coordonnées inventées",
        sources_text="HCP RGPH 2024 ; OpenStreetMap ; Copernicus DEM GLO-30",
        out_stem=MAPS / "pilot_chefchaouen_douars",
        panel_draw_fns=[draw_douars_panel],
        dem_metric_path=INTERIM / "rasters" / "chefchaouen_dem_30m.tif",
        figsize=DEFAULT_FIGSIZE,
    )
    print(f"Wrote pilot map to {MAPS / 'pilot_chefchaouen_douars.png'} & .svg")


def main() -> None:
    TABLES.mkdir(parents=True, exist_ok=True)
    MAPS.mkdir(parents=True, exist_ok=True)

    print("Step 1: Loading inputs...")
    douars_df = pd.read_csv(INTERIM / "hcp_douars.csv", dtype={"commune_code": str, "douar_code": str})
    communes_gdf = gpd.read_file(INTERIM / "osm" / "tth_communes.gpkg")
    communes_gdf["commune_code"] = communes_gdf["commune_code"].astype(str)

    print("Step 2: Loading and spatially joining OSM place nodes...")
    osm_places = load_osm_places(communes_gdf)
    print(f"Extracted {len(osm_places)} OSM settlement nodes inside TTH communes.")

    print("Step 3: Geolocating 3,017 douars (zero synthetic fallback)...")
    douars_gdf = geolocate_douars(douars_df, communes_gdf, osm_places)

    # Save outputs (parquet holds full 3,017 inventory including unlocated rows; GeoJSON holds located features)
    out_geojson = INTERIM / "douars_geolocated.geojson"
    out_parquet = INTERIM / "douars_geolocated.parquet"
    douars_gdf[douars_gdf.geometry.notna()].to_file(out_geojson, driver="GeoJSON")
    douars_gdf.to_parquet(out_parquet)
    print(f"Saved {len(douars_gdf)} douars to {out_parquet} ({int(douars_gdf.geometry.notna().sum())} located to {out_geojson})")

    # Generate summary report
    summary = (
        douars_gdf.groupby(["province_fr", "confidence"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    for col in ("high", "medium", "unlocated"):
        if col not in summary.columns:
            summary[col] = 0
    summary["total"] = summary["high"] + summary["medium"] + summary["unlocated"]
    summary["located_pct"] = ((summary["high"] + summary["medium"]) / summary["total"] * 100).round(1)
    summary["high_pct"] = (summary["high"] / summary["total"] * 100).round(1)
    summary.to_csv(TABLES / "douar_geolocation_summary.csv", index=False)
    print("\nDouar Geolocation Summary by Province:")
    print(summary.to_string(index=False))

    print("\nStep 4: Generating pilot map for Chefchaouen...")
    generate_pilot_map(douars_gdf, communes_gdf)
    print("Stage 03 complete!")


if __name__ == "__main__":
    main()
