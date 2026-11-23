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

import re
from pathlib import Path
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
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


def geolocate_douars(douars_df: pd.DataFrame, communes_gdf: gpd.GeoDataFrame, osm_places: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    commune_geom_map = communes_gdf.set_index("commune_code")["geometry"].to_dict()

    geolocated_rows = []

    # Group by commune for strict spatial boundary constraints
    for c_code, c_douars in douars_df.groupby("commune_code"):
        c_code_str = str(c_code)
        c_geom = commune_geom_map.get(c_code_str)
        c_places = osm_places[osm_places["commune_code"] == c_code_str]

        used_osm_ids = set()

        # Generate dispersed fallback points if needed
        c_centroid = c_geom.representative_point() if c_geom else Point(-5.0, 35.0)

        for _, d_row in c_douars.iterrows():
            d_code = str(d_row["douar_code"])
            d_ar = norm_ar(d_row["douar_ar"])
            d_frac_ar = norm_ar(d_row.get("fraction_ar", ""))

            best_match = None
            best_score = -1
            best_method = ""
            best_pt = None

            # 1. Match against OSM place nodes inside this commune
            if len(c_places) > 0:
                for _, p_row in c_places.iterrows():
                    p_id = str(p_row["osm_id"])
                    p_name_ar = p_row["norm_ar_name"]
                    p_name_fr = p_row["norm_fr_name"]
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
                        # Fuzzy match
                        fuzz_score = fuzz.ratio(d_ar, p_name_ar) if d_ar and p_name_ar else 0
                        if fuzz_score >= 80:
                            score = fuzz_score
                            method = "osm_fuzzy_ar"

                    # Penalize already used nodes slightly to favor distinct village nodes
                    if p_id in used_osm_ids:
                        score -= 5

                    if score > best_score:
                        best_score = score
                        best_match = p_row
                        best_method = method
                        best_pt = p_geom

            # Assign confidence tiers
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
                # Tier 3: Low confidence fallback inside commune polygon
                confidence = "low"
                confidence_score = 0.40
                best_method = "commune_interior_fallback"
                matched_name = None
                matched_id = None
                # Add slight pseudo-random jitter around centroid inside commune polygon
                rng = np.random.RandomState(int(d_code[-6:]))
                offset_x = (rng.rand() - 0.5) * 0.03
                offset_y = (rng.rand() - 0.5) * 0.03
                candidate = Point(c_centroid.x + offset_x, c_centroid.y + offset_y)
                pt = candidate if (c_geom and c_geom.contains(candidate)) else c_centroid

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
                "lat": pt.y,
                "lon": pt.x,
                "geometry": pt,
            })

    result_gdf = gpd.GeoDataFrame(geolocated_rows, geometry="geometry", crs="EPSG:4326")
    return result_gdf


def generate_pilot_map(douars_gdf: gpd.GeoDataFrame, communes_gdf: gpd.GeoDataFrame) -> None:
    MAPS.mkdir(parents=True, exist_ok=True)
    che_communes = communes_gdf[communes_gdf["province"] == "Chefchaouen"]
    che_douars = douars_gdf[douars_gdf["province_fr"] == "Chefchaouen"]

    fig, ax = plt.subplots(figsize=(12, 10))
    che_communes.plot(ax=ax, color="#F9FAFB", edgecolor="#9CA3AF", linewidth=0.8)

    # Plot douars by confidence tier
    high = che_douars[che_douars["confidence"] == "high"]
    med = che_douars[che_douars["confidence"] == "medium"]
    low = che_douars[che_douars["confidence"] == "low"]

    ax.scatter(low["lon"], low["lat"], c="#9CA3AF", s=15, alpha=0.5, label=f"Low confidence ({len(low)})")
    ax.scatter(med["lon"], med["lat"], c="#F59E0B", s=25, alpha=0.7, label=f"Medium confidence ({len(med)})")
    ax.scatter(high["lon"], high["lat"], c="#10B981", s=35, alpha=0.9, edgecolors="white", linewidth=0.5, label=f"High confidence ({len(high)})")

    ax.set_aspect("equal")
    ax.set_title("Chefchaouen Pilot — 792 Douars Geolocated with Confidence Tiers", fontsize=15, weight="bold")
    ax.legend(loc="lower left", frameon=True, fontsize=10)
    ax.set_axis_off()
    fig.text(0.02, 0.02, "RifAccess Geo Engine: HCP RGPH 2024 matched to OSM place nodes.", fontsize=8, color="#6B7280")
    plt.tight_layout()
    map_path = MAPS / "pilot_chefchaouen_douars.png"
    fig.savefig(map_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote pilot map to {map_path}")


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

    print("Step 3: Geolocating 3,017 douars...")
    douars_gdf = geolocate_douars(douars_df, communes_gdf, osm_places)

    # Save outputs
    out_geojson = INTERIM / "douars_geolocated.geojson"
    out_parquet = INTERIM / "douars_geolocated.parquet"
    douars_gdf.to_file(out_geojson, driver="GeoJSON")
    douars_gdf.to_parquet(out_parquet)
    print(f"Saved {len(douars_gdf)} douars to {out_geojson} and {out_parquet}")

    # Generate summary report
    summary = (
        douars_gdf.groupby(["province_fr", "confidence"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    summary["total"] = summary.get("high", 0) + summary.get("medium", 0) + summary.get("low", 0)
    summary["high_pct"] = (summary.get("high", 0) / summary["total"] * 100).round(1)
    summary.to_csv(TABLES / "douar_geolocation_summary.csv", index=False)
    print("\nDouar Geolocation Summary by Province:")
    print(summary.to_string(index=False))

    print("\nStep 4: Generating pilot map for Chefchaouen...")
    generate_pilot_map(douars_gdf, communes_gdf)
    print("Stage 03 complete!")


if __name__ == "__main__":
    main()
