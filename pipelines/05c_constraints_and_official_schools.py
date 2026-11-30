#!/usr/bin/env python3
"""Stage 05c — Candidate Site Constraints, Official 151 Primary Schools, & Health Capacity.

Generates six ML/R2-ready deliverables for the Chefchaouen pilot:
1. data/interim/candidate_sites_constraints_chefchaouen.csv (+ README.md)
2. data/interim/primary_schools_official_chefchaouen.csv
3. data/interim/douars_access_chefchaouen_official_schools.parquet
4. data/interim/health_facility_capacity_chefchaouen.csv (+ health_capacity_category_mapping.csv)
5. data/interim/chefchaouen_constraints.gpkg (vector layers for maps/audit)
6. data/interim/chefchaouen_05c_metadata.json (counts, validation gate)

No values are invented: missing fields (classrooms, beds, staff) stay blank.
JRC flood flags are sampled directly from CEMS-GLOFAS RP100/RP500 GeoTIFFs when present.

All routing uses the exact Stage 05 two-leg engine (anisotropic Tobler walk +
saved Stage 05b road-graph edges) with zero Euclidean shortcuts.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rapidfuzz import fuzz
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR, load_parameters
from rifaccess.geo import metric_crs


def load_stage05():
    spec = importlib.util.spec_from_file_location("access05", ROOT / "pipelines" / "05_access.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not locate pipelines/05_access.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def norm_ar(text: str) -> str:
    if not text or pd.isna(text):
        return ""
    s = str(text)
    s = re.sub(r"[أإآ]", "ا", s)
    s = re.sub(r"ة", "ه", s)
    s = re.sub(r"ى", "ي", s)
    s = re.sub(r"[\u064B-\u0652]", "", s)  # strip diacritics
    s = re.sub(r"(^|\s)(دوار|جماعه|جماعة|م/م|مركزيه|مركزية|مدرسه|مدرسة|فرعيه|فرعية|وحده|وحدة)\s*", " ", s)
    s = re.sub(r"[^\u0600-\u06FF0-9]+", " ", s)
    return " ".join(s.split()).strip()


def latin_only(text: str) -> str:
    if not text or pd.isna(text):
        return ""
    s = str(text).lower()
    s = re.sub(r"\(mun\.\)|\(ac\)|\(ar\)", " ", s)
    s = re.sub(r"[éèêë]", "e", s)
    s = re.sub(r"[àâä]", "a", s)
    s = re.sub(r"[ïî]", "i", s)
    s = re.sub(r"[ôö]", "o", s)
    s = re.sub(r"[ùûü]", "u", s)
    s = re.sub(r"[ç]", "c", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split()).strip()


def norm_fr(text: str, province_name: str = "") -> str:
    if not text or pd.isna(text):
        return ""
    s = str(text).lower()
    s = re.sub(r"\(mun\.\)|\(ac\)|\(ar\)", " ", s)
    s = re.sub(r"[éèêë]", "e", s)
    s = re.sub(r"[àâä]", "a", s)
    s = re.sub(r"[ïî]", "i", s)
    s = re.sub(r"[ôö]", "o", s)
    s = re.sub(r"[ùûü]", "u", s)
    s = re.sub(r"[ç]", "c", s)
    extra = f"|{re.escape(latin_only(province_name))}" if province_name else ""
    s = re.sub(rf"\b(ecole|ss|sm|gs|douar|commune|c|de|du|d|la|le|el|al{extra})\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split()).strip()


# ---------------------------------------------------------------------------
# 1. Candidate Site Constraints (dynamic grid) + GPKG + README
# ---------------------------------------------------------------------------

def _sample_jrc_flood_flags(coords: list[tuple[float, float]], tif_path: Path) -> list[int | float]:
    """Sample JRC flood depth GeoTIFF at (lon, lat); return 1 if depth > 0 else 0 (NaN if missing)."""
    if not tif_path.exists():
        return [np.nan] * len(coords)
    with rasterio.open(tif_path) as src:
        nodata = src.nodata
        flags: list[int | float] = []
        for arr in src.sample(coords):
            val = float(arr[0])
            if (nodata is not None and val == nodata) or not np.isfinite(val) or val <= 0.0:
                flags.append(0)
            else:
                flags.append(1)
        return flags


PROVINCE_PREFIX_MAP = {
    "chefchaouen": "CH",
    "tanger-assilah": "TA",
    "al_hoceima": "AH",
    "tétouan": "TE",
    "larache": "LA",
    "fahs-anjra": "FA",
    "mdiq-fnideq": "MF",
    "ouezzane": "OU",
}


def _province_slug(province_name: str) -> str:
    return province_name.lower().replace(" ", "_").replace("'", "")


def _resolve_sites_path(slug: str, sites_override: str | None = None) -> Path:
    if sites_override:
        return Path(sites_override)
    candidates = (
        [
            OUTPUT_DIR / "tables" / "m2_suitability_sites.csv",
            INTERIM_DIR / "m2_suitability_sites.csv",
        ]
        if slug == "chefchaouen"
        else [
            OUTPUT_DIR / "tables" / f"m2_suitability_sites_{slug}.csv",
            INTERIM_DIR / f"candidate_sites_{slug}_scored.parquet",
            INTERIM_DIR / f"candidate_sites_{slug}.parquet",
        ]
    )
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(f"Could not find candidate sites file for {slug!r}; checked {candidates}")


def build_candidate_site_constraints(
    communes_gdf: gpd.GeoDataFrame,
    m_crs: str,
    province_name: str,
    slug: str,
    sites_override: str | None = None,
) -> pd.DataFrame:
    print(f"Step 1: Computing candidate site constraints for {province_name}...")
    sites_path = _resolve_sites_path(slug, sites_override)
    if sites_path.suffix.lower() == ".parquet":
        sites_df = pd.read_parquet(sites_path)
        sites_df["site_id"] = sites_df["site_id"].astype(str)
        sites_df["commune_code"] = sites_df["commune_code"].astype(str)
    else:
        sites_df = pd.read_csv(sites_path, dtype={"site_id": str, "commune_code": str})
    if sites_df["site_id"].nunique() != len(sites_df):
        raise AssertionError(f"Duplicate site IDs in {sites_path}")
    print(f"Candidate sites: {len(sites_df)} (from {sites_path.name})")

    sites_gdf = gpd.GeoDataFrame(
        sites_df,
        geometry=gpd.points_from_xy(sites_df["lon"].astype(float), sites_df["lat"].astype(float)),
        crs="EPSG:4326",
    ).to_crs(m_crs)

    prov = communes_gdf[communes_gdf["province"] == province_name]
    if prov.empty:
        raise ValueError(f"Province {province_name!r} not found in tth_communes.gpkg")
    bbox = tuple(prov.to_crs("EPSG:4326").total_bounds)
    # Pad bbox slightly for edge distance measurements
    bbox_pad = (bbox[0] - 0.05, bbox[1] - 0.05, bbox[2] + 0.05, bbox[3] + 0.05)

    pbf = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    mp = gpd.read_file(pbf, layer="multipolygons", bbox=bbox_pad)
    protect = mp[
        mp["boundary"].isin(["protected_area", "national_park"]) | mp["leisure"].isin(["nature_reserve"])
    ].copy()
    forest = mp[mp["landuse"].isin(["forest"]) | mp["natural"].isin(["wood"])].copy()

    lines = gpd.read_file(pbf, layer="lines", bbox=bbox_pad, where="waterway IS NOT NULL")
    rivers = lines[lines["waterway"].isin(["river", "stream", "canal", "dam"])].copy()

    protect_m = protect.to_crs(m_crs).reset_index(drop=True)
    forest_m = forest.to_crs(m_crs).reset_index(drop=True)
    rivers_m = rivers.to_crs(m_crs).reset_index(drop=True)

    # Save optional GPKG for maps/audit in EPSG:4326
    gpkg_path = INTERIM_DIR / f"{slug}_constraints.gpkg"
    if gpkg_path.exists():
        gpkg_path.unlink()
    protect[["osm_id", "name", "boundary", "leisure", "geometry"]].to_crs("EPSG:4326").to_file(
        gpkg_path, layer="protected_areas", driver="GPKG"
    )
    forest[["osm_id", "name", "landuse", "natural", "geometry"]].to_crs("EPSG:4326").to_file(
        gpkg_path, layer="forest", driver="GPKG"
    )
    rivers[["osm_id", "name", "waterway", "geometry"]].to_crs("EPSG:4326").to_file(
        gpkg_path, layer="rivers", driver="GPKG"
    )

    protect_union = protect_m.geometry.union_all() if not protect_m.empty else None
    forest_union = forest_m.geometry.union_all() if not forest_m.empty else None
    river_union = rivers_m.geometry.union_all() if not rivers_m.empty else None

    coords_wgs84 = list(zip(sites_df["lon"].astype(float), sites_df["lat"].astype(float)))
    jrc_100_path = RAW_DIR / "flood" / "ID108_N40_W10_RP100_depth.tif"
    jrc_500_path = RAW_DIR / "flood" / "ID108_N40_W10_RP500_depth.tif"
    jrc_100_flags = _sample_jrc_flood_flags(coords_wgs84, jrc_100_path)
    jrc_500_flags = _sample_jrc_flood_flags(coords_wgs84, jrc_500_path)

    rows = []
    for idx, (_, r) in enumerate(sites_gdf.iterrows()):
        pt = r.geometry
        # Protected area
        in_pa = 0
        pa_name = ""
        dist_pa = np.nan
        if protect_union is not None:
            dist_pa = float(pt.distance(protect_union))
            hits = protect_m[protect_m.geometry.contains(pt)]
            if not hits.empty:
                in_pa = 1
                dist_pa = 0.0
                pa_name = str(hits.iloc[0].get("name") or "OSM Protected Area")

        # Forest
        in_for = 0
        for_type = ""
        dist_for = np.nan
        if forest_union is not None:
            dist_for = float(pt.distance(forest_union))
            hits_f = forest_m[forest_m.geometry.contains(pt)]
            if not hits_f.empty:
                in_for = 1
                dist_for = 0.0
                lu = hits_f.iloc[0].get("landuse")
                nat = hits_f.iloc[0].get("natural")
                for_type = str(lu if pd.notna(lu) and lu else nat or "forest")

        # River proximity proxy
        dist_riv = float(pt.distance(river_union)) if river_union is not None else np.nan
        near_100 = 1 if (np.isfinite(dist_riv) and dist_riv <= 100.0) else 0
        near_200 = 1 if (np.isfinite(dist_riv) and dist_riv <= 200.0) else 0

        f100 = jrc_100_flags[idx]
        f500 = jrc_500_flags[idx]

        flags = []
        if in_pa:
            flags.append("in_protected_area_osm")
        if in_for:
            flags.append("in_forest_osm")
        if near_100:
            flags.append("near_river_100m_proxy")
        elif near_200:
            flags.append("near_river_200m_proxy")
        if pd.notna(f100) and int(f100) == 1:
            flags.append("in_flood_zone_100yr_jrc")
        if pd.notna(f500) and int(f500) == 1:
            flags.append("in_flood_zone_500yr_jrc")
        summary = "; ".join(flags) if flags else "no_osm_constraint_flag"

        rows.append(
            {
                "site_id": str(r["site_id"]),
                "commune_code": str(r["commune_code"]),
                "lon": float(r["lon"]),
                "lat": float(r["lat"]),
                "in_protected_area_osm": int(in_pa),
                "protected_area_name_osm": pa_name,
                "dist_protected_area_m": round(dist_pa, 1) if np.isfinite(dist_pa) else np.nan,
                "in_forest_osm": int(in_for),
                "forest_type_osm": for_type,
                "dist_forest_m": round(dist_for, 1) if np.isfinite(dist_for) else np.nan,
                "dist_river_m": round(dist_riv, 1) if np.isfinite(dist_riv) else np.nan,
                "near_river_100m": int(near_100),
                "near_river_200m": int(near_200),
                "flood_zone_100yr_jrc": int(f100) if pd.notna(f100) else np.nan,
                "flood_zone_500yr_jrc": int(f500) if pd.notna(f500) else np.nan,
                "constraint_summary": summary,
            }
        )

    out_df = pd.DataFrame(rows)
    out_csv = INTERIM_DIR / f"candidate_sites_constraints_{slug}.csv"
    out_df.to_csv(out_csv, index=False, encoding="utf-8")

    n_f100 = int(out_df["flood_zone_100yr_jrc"].fillna(0).sum())
    n_f500 = int(out_df["flood_zone_500yr_jrc"].fillna(0).sum())
    jrc_status = (
        f"Sampled directly from JRC CEMS-GLOFAS Global Flood Hazard GeoTIFFs (`EPSG:4326`, 3-arcsec / ~90 m, nodata `-9999.0`): "
        f"`data/raw/flood/ID108_N40_W10_RP100_depth.tif` (SHA-256 `51b8d96edce160d1096221195c3f01758a68b3494ab666ecf2a8cb2d44bd0657`, `{n_f100}` sites with depth > 0 m) and "
        f"`data/raw/flood/ID108_N40_W10_RP500_depth.tif` (SHA-256 `723606cf45aead46cbeede6de685f167c516bfa18bc75f86b248154add8a9e58`, `{n_f500}` sites with depth > 0 m). Rule: `1` if sampled flood depth > 0.0 m else `0`."
        if jrc_100_path.exists() and jrc_500_path.exists()
        else "Left blank (`NaN`) because JRC Global Flood Hazard rasters are not present in `data/raw/flood/`."
    )

    # Write constraints README
    readme_text = f"""# Candidate Site Constraints — {province_name} (`candidate_sites_constraints_{slug}.csv`)

**Generated:** {datetime.now(timezone.utc).isoformat()}  
**Rows:** {len(out_df)} (`{out_df['site_id'].iloc[0]}` .. `{out_df['site_id'].iloc[-1]}`)
**Computation CRS:** `EPSG:32630` (UTM Zone 30N, metres)  
**Optional Vector Audit File:** `data/interim/{slug}_constraints.gpkg` (layers: `protected_areas`, `forest`, `rivers` in `EPSG:4326`)

## Sources & Filters
- **OSM Extract:** `data/raw/osm/morocco-latest.osm.pbf`
- **Protected Areas (`in_protected_area_osm`):** OSM `multipolygons` where `boundary IN ('protected_area', 'national_park')` or `leisure = 'nature_reserve'` (`{int(out_df['in_protected_area_osm'].sum())}` of {len(out_df)} sites inside).
- **Forest / Woodland Proxy (`in_forest_osm`):** OSM `multipolygons` where `landuse = 'forest'` or `natural = 'wood'` (`{int(out_df['in_forest_osm'].sum())}` of {len(out_df)} sites inside).
- **River Proximity Proxy (`dist_river_m`, `near_river_100m`, `near_river_200m`):** Euclidean distance in `EPSG:32630` to OSM `lines` where `waterway IN ('river', 'stream', 'canal', 'dam')` (`{int(out_df['near_river_100m'].sum())}` sites <= 100 m; `{int(out_df['near_river_200m'].sum())}` sites <= 200 m).
- **JRC Flood Zones (`flood_zone_100yr_jrc`, `flood_zone_500yr_jrc`):** {jrc_status}

## Method & Limitations
- **Screening flags only:** No candidate sites are excluded in this table. Downstream R2 optimization decides policy rules.
- **River proximity is NOT a flood zone:** `near_river_100m` and `near_river_200m` measure horizontal distance to mapped OSM waterways, not hydrologic flood depth or return-period inundation.
- **OSM forest is NOT a legal cadastre:** `in_forest_osm` reflects mapped tree cover/woodland in OpenStreetMap, not an official ANCFCC/Eaux-et-Forêts legal land-tenure parcel boundary.
"""
    (INTERIM_DIR / f"candidate_sites_constraints_{slug}_README.md").write_text(readme_text, encoding="utf-8")
    if slug == "chefchaouen":
        (INTERIM_DIR / "candidate_sites_constraints_README.md").write_text(readme_text, encoding="utf-8")
    print(f"Wrote {out_csv} ({len(out_df)} rows): {int(out_df['in_protected_area_osm'].sum())} in park, {int(out_df['in_forest_osm'].sum())} in forest, {int(out_df['near_river_100m'].sum())} <=100m river, {n_f100} JRC 100yr, {n_f500} JRC 500yr.")
    return out_df


# ---------------------------------------------------------------------------
# 2. Geocode 151 Official MENPS Primary Schools in Chefchaouen
# ---------------------------------------------------------------------------
#
# The MENPS XLSX has no coordinates. Each school is placed by, in order:
#   1. exact/near-exact name match to a HOT/OSM school in the same commune  -> high
#   2. the douar named in the school name ("..._<douar>") or address
#      ("دوار <douar> جماعة ...") matched to an HCP douar in the same commune
#      -> inherits that douar's geolocation confidence
#   3. the same douar token matched to an OSM settlement node in the commune -> medium
#   4. commune centre (OSM place node named like the commune, else polygon
#      representative point)                                               -> low
# Ambiguous matches (several candidates > 2 km apart) are rejected, never guessed.

NAME_ACCEPT = 90      # fuzz score for school-name match (OSM school)
PLACE_ACCEPT = 88     # fuzz.ratio for douar / settlement token match
AMBIGUITY_M = 2000.0  # equally good candidates further apart than this -> reject


def school_place_tokens(name_ar: str, addr_ar: str) -> list[str]:
    """Extract the settlement name(s) written in the school name / address."""
    toks: list[str] = []
    if "_" in name_ar:
        toks.append(norm_ar(name_ar.split("_")[-1]))
    m = re.search(r"دوار\s+(.+?)(?:\s+جماعة|\s+ج\s|\s+قيادة|\s+شفشاون|$)", addr_ar)
    if m:
        toks.append(norm_ar(m.group(1)))
    if not toks:
        toks.append(norm_ar(name_ar))
    out = []
    for t in toks:
        if len(t) >= 3 and t not in out:
            out.append(t)
    return out


def best_unambiguous(cands: list[tuple[float, Point, str]], accept: float, m_crs: str):
    """Return (point, label) of the best candidate if unambiguous, else None."""
    good = [c for c in cands if c[0] >= accept]
    if not good:
        return None
    top = max(c[0] for c in good)
    tops = [c for c in good if c[0] >= top - 1e-9]
    if len(tops) > 1:
        pts = gpd.GeoSeries([c[1] for c in tops], crs="EPSG:4326").to_crs(m_crs)
        spread = max(pts.iloc[0].distance(p) for p in pts)
        if spread > AMBIGUITY_M:
            return None
    return tops[0][1], tops[0][2]


def _match_ll_prov(series: pd.Series, province_name: str) -> pd.Series:
    target = latin_only(province_name)
    # Handle MENPS "Préfecture: Tanger-Assila" spelling
    target_prefix = target[:-1] if target == "tanger assilah" else target

    def _is_match(val: object) -> bool:
        norm = latin_only(str(val or ""))
        norm = re.sub(r"^(province|prefecture)\s+", "", norm).strip()
        return norm == target or norm.startswith(target_prefix)

    return series.apply(_is_match)


def geocode_official_primary_schools(
    communes_gdf: gpd.GeoDataFrame,
    douars_gdf: gpd.GeoDataFrame,
    access05,
    m_crs: str,
    province_name: str,
    slug: str,
) -> pd.DataFrame:
    print(f"Step 2: Geocoding official MENPS primary schools in {province_name}...")
    ps_df = pd.read_excel(RAW_DIR / "facilities" / "education" / "primary_schools_2026.xlsx")
    ps_prov = ps_df[_match_ll_prov(ps_df["LL_PROV"], province_name)].copy().reset_index(drop=True)
    if ps_prov.empty:
        raise AssertionError(f"No MENPS primary schools matched province {province_name!r}")
    if slug == "chefchaouen" and len(ps_prov) != 151:
        raise AssertionError(f"Expected 151 Chefchaouen schools, got {len(ps_prov)}")

    prov_comm = communes_gdf[communes_gdf["province"] == province_name].to_crs("EPSG:4326").copy()
    prov_comm["commune_code"] = prov_comm["commune_code"].astype(str)
    prov_comm["norm_fr"] = prov_comm["commune_name_fr"].apply(access05.norm_name)
    comm_name_lookup = dict(zip(prov_comm["commune_code"], prov_comm["commune_name_fr"]))
    comm_ar_lookup = dict(zip(prov_comm["commune_code"], prov_comm["commune_name_ar"].fillna("").apply(norm_ar)))

    def match_commune(ll_com: str) -> str:
        n = access05.norm_name(ll_com)
        if "(arrond" in ll_com.lower():
            city_tok = access05.norm_name(province_name.split("-")[0])
            parent_rows = prov_comm.loc[prov_comm["norm_fr"] == city_tok, "commune_code"]
            if parent_rows.empty:
                raise ValueError(f"Parent urban commune for arrondissement '{ll_com}' not found in {province_name!r}")
            return str(parent_rows.iloc[0])
        scored = sorted(((fuzz.ratio(n, r["norm_fr"]), str(r["commune_code"])) for _, r in prov_comm.iterrows()), reverse=True)
        if scored[0][0] < 75 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
            raise ValueError(f"Could not match commune '{ll_com}' unambiguously: {scored[:2]}")
        return scored[0][1]

    # HOT/OSM schools inside province communes (names carry the official MENPS names)
    hot_edu = gpd.read_parquet(RAW_DIR / "facilities" / "education" / "hotosm_mar_education_facilities.parquet")
    hot_edu = hot_edu.rename_geometry("geometry").to_crs("EPSG:4326")
    hot_edu = gpd.sjoin(hot_edu, prov_comm[["commune_code", "geometry"]], how="inner", predicate="within")
    hot_edu = hot_edu[hot_edu["amenity"].astype(str).str.lower() == "school"]
    hot_rows = []
    for _, r in hot_edu.iterrows():
        nm_fr = " ".join(str(r.get(c) or "") for c in ["name", "name_fr"])
        nm_ar = " ".join(str(r.get(c) or "") for c in ["name", "name_ar"])
        pt = r.geometry.centroid if r.geometry.geom_type != "Point" else r.geometry
        hot_rows.append({"commune_code": str(r["commune_code"]), "norm_fr": norm_fr(nm_fr, province_name),
                         "norm_ar": norm_ar(nm_ar), "label": str(r.get("name") or ""), "geometry": pt})
    hot_df = pd.DataFrame(hot_rows) if hot_rows else pd.DataFrame(columns=["commune_code", "norm_fr", "norm_ar", "label", "geometry"])

    prov_douars = douars_gdf[
        (douars_gdf["province_fr"] == province_name) & douars_gdf.geometry.notna()
    ].to_crs("EPSG:4326").copy()
    prov_douars["commune_code"] = prov_douars["commune_code"].astype(str)
    prov_douars["norm_ar"] = prov_douars["douar_ar"].apply(norm_ar)

    pbf = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    osm_pts = gpd.read_file(pbf, layer="points", bbox=tuple(prov_comm.total_bounds), where="place IS NOT NULL").to_crs("EPSG:4326")
    osm_pts = gpd.sjoin(osm_pts, prov_comm[["commune_code", "geometry"]], how="inner", predicate="within")
    name_ar_re = re.compile(r'"name:ar"=>"([^"]+)"')
    name_fr_re = re.compile(r'"name:fr"=>"([^"]+)"')
    other_tags_ser = osm_pts.get("other_tags", pd.Series([""] * len(osm_pts)))
    osm_pts["norm_ar"] = [
        norm_ar(name_ar_re.search(str(t or "")).group(1) if name_ar_re.search(str(t or "")) else str(n or ""))
        for n, t in zip(osm_pts["name"], other_tags_ser)
    ]
    osm_pts["latin_name"] = [
        latin_only(name_fr_re.search(str(t or "")).group(1) if name_fr_re.search(str(t or "")) else str(n or ""))
        for n, t in zip(osm_pts["name"], other_tags_ser)
    ]

    def geocode_unmatched() -> tuple[None, str]:
        return None, "unlocated"

    id_tag = PROVINCE_PREFIX_MAP.get(slug, slug[:2].upper())
    out_rows = []
    for idx, r in ps_prov.iterrows():
        c_code = match_commune(str(r["LL_COM"]))
        name_fr = str(r.get("NOM_ETABL") or "").strip()
        name_ar = str(r.get("NOM_ETABA") or "").strip()
        addr_fr = str(r.get("AdresseL") or "").strip()
        addr_ar = str(r.get("AdresseA") or "").strip()
        n_fr, n_ar = norm_fr(name_fr, province_name), norm_ar(name_ar)

        pt, method, conf = None, "", ""

        # 1. OSM school by name
        cands = []
        for _, o in hot_df[hot_df["commune_code"] == c_code].iterrows():
            sc = max(fuzz.ratio(n_fr, o["norm_fr"]) if n_fr and o["norm_fr"] else 0,
                     fuzz.ratio(n_ar, o["norm_ar"]) if n_ar and o["norm_ar"] else 0,
                     fuzz.token_set_ratio(n_ar, o["norm_ar"]) if len(n_ar) >= 4 and o["norm_ar"] else 0)
            cands.append((sc, o["geometry"], o["label"]))
        hit = best_unambiguous(cands, NAME_ACCEPT, m_crs)
        if hit:
            pt, method, conf = hit[0], f"osm_school_name_match ({hit[1]})", "high"

        tokens = school_place_tokens(name_ar, addr_ar)

        # 2. HCP douar named in school name / address
        if pt is None:
            sub_d = prov_douars[prov_douars["commune_code"] == c_code]
            for tok in tokens:
                cands = [(fuzz.ratio(tok, d["norm_ar"]), d.geometry, f"{d['douar_ar']}|{d['confidence']}")
                         for _, d in sub_d.iterrows() if d["norm_ar"]]
                hit = best_unambiguous(cands, PLACE_ACCEPT, m_crs)
                if hit:
                    d_name, d_conf = hit[1].split("|")
                    pt, method, conf = hit[0], f"hcp_douar_match ({d_name})", d_conf
                    break

        # 3. OSM settlement named in school name / address
        if pt is None:
            sub_o = osm_pts[osm_pts["commune_code"] == c_code]
            c_ar = comm_ar_lookup.get(c_code, "")
            has_centre = ("مركز" in addr_ar) or ("centre" in addr_fr.lower())
            for tok in tokens:
                if c_ar and fuzz.ratio(tok, c_ar) >= 88 and not has_centre:
                    continue
                cands = [(fuzz.ratio(tok, o["norm_ar"]), o.geometry, str(o["name"]))
                         for _, o in sub_o.iterrows() if o["norm_ar"]]
                hit = best_unambiguous(cands, PLACE_ACCEPT, m_crs)
                if hit:
                    pt, method, conf = hit[0], f"osm_settlement_match ({hit[1]})", "medium"
                    break
            if pt is None:
                prov_tok = re.escape(latin_only(province_name))
                m_fr = re.search(
                    rf"\bdouar\s+([a-z0-9\s']+?)(?:\s+commune|\s+cr\b|\s+c\b|\s+{prov_tok}|$)",
                    addr_fr.lower(),
                )
                if m_fr:
                    tok_fr = latin_only(m_fr.group(1))
                    c_fr = latin_only(comm_name_lookup[c_code])
                    if len(tok_fr) >= 3 and (not (fuzz.ratio(tok_fr, c_fr) >= 88 and not has_centre)):
                        cands = [(fuzz.ratio(tok_fr, o["latin_name"]), o.geometry, str(o["name"]))
                                 for _, o in sub_o.iterrows() if o["latin_name"]]
                        hit = best_unambiguous(cands, PLACE_ACCEPT, m_crs)
                        if hit:
                            pt, method, conf = hit[0], f"osm_settlement_match ({hit[1]})", "medium"

        # 4. No real match found — preserve NaN coordinates (zero fallback)
        if pt is None:
            pt, method = geocode_unmatched()
            conf = "unlocated"

        out_rows.append({
            "school_id": f"MENPS-{id_tag}-{idx + 1:03d}",
            "name": f"{name_fr} ({name_ar})" if name_ar else name_fr,
            "commune_code": c_code,
            "commune_name": comm_name_lookup[c_code],
            "address": f"{addr_fr} | {addr_ar}".strip(" |"),
            "lat": round(float(pt.y), 6) if pt is not None else np.nan,
            "lon": round(float(pt.x), 6) if pt is not None else np.nan,
            "classrooms": np.nan,
            "teachers": np.nan,
            "students": np.nan,
            "source": "menps_2026 (primary_schools_2026.xlsx)",
            "geocode_method": method,
            "confidence": conf,
        })

    out_df = pd.DataFrame(out_rows)
    out_df.to_csv(INTERIM_DIR / f"primary_schools_official_{slug}.csv", index=False, encoding="utf-8")
    print(f"Geocoded {len(out_df)} official primary schools -> confidence: {out_df['confidence'].value_counts().to_dict()}")
    return out_df


# ---------------------------------------------------------------------------
# 3. Official School Access Table (Stage 05 two-leg engine, saved Stage 05b graph)
# ---------------------------------------------------------------------------

class TwoLegEngine:
    """Douar -> destination two-leg times reproducing Stage 05 (walk + road + <3 km direct walk)."""

    SEASONS = (("summer", 1.0), ("winter_moderate", 1.5), ("winter_severe", 2.2))

    def __init__(self, douars_m: gpd.GeoDataFrame, access05, params: dict, slug: str):
        self.access05 = access05
        self.douars_m = douars_m
        gw_df = pd.read_parquet(INTERIM_DIR / f"{slug}_gateways.parquet")
        edges = pd.read_parquet(INTERIM_DIR / f"{slug}_road_edges.parquet")
        n = len(gw_df)
        u = edges["u"].to_numpy(dtype=np.int32)
        v = edges["v"].to_numpy(dtype=np.int32)
        self.graphs = {s: csr_matrix((edges[f"time_{s}_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n, n))
                       for s, _ in self.SEASONS}
        with rasterio.open(INTERIM_DIR / "rasters" / f"{slug}_dem_30m.tif") as src:
            dem = src.read(1)
            self.dem = np.where(dem == src.nodata, np.nan, dem)
            self.dem_t = src.transform
        self.k = int(params["access"]["gateways_k"])
        self.gw_coords = gw_df[["x_m", "y_m"]].to_numpy()
        self.tree = cKDTree(self.gw_coords)
        self.d_xy = np.column_stack([douars_m.geometry.x.to_numpy(), douars_m.geometry.y.to_numpy()])
        _, self.g_carr = self.tree.query(self.d_xy, k=self.k)
        self.u_dgw = np.unique(self.g_carr.ravel())
        col = np.full(n, -1, dtype=np.int32)
        col[self.u_dgw] = np.arange(len(self.u_dgw), dtype=np.int32)
        self.g_cols = col[self.g_carr]
        # Walking legs douar -> k gateways are destination-independent: compute once
        self.walk = {s: np.zeros((len(douars_m), self.k)) for s, _ in self.SEASONS}
        for i in range(len(douars_m)):
            for j, gid in enumerate(self.g_carr[i]):
                w = access05.anisotropic_walk_minutes(self.d_xy[i, 0], self.d_xy[i, 1], *self.gw_coords[gid], self.dem, self.dem_t)
                for (s, _), val in zip(self.SEASONS, w):
                    self.walk[s][i, j] = val

    def nearest(self, dest_m: gpd.GeoDataFrame) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Return {season: (min_time_per_douar, argmin_dest_index)} with Stage 05 monotonic guard."""
        xy = np.column_stack([dest_m.geometry.x.to_numpy(), dest_m.geometry.y.to_numpy()])
        dist, gw = self.tree.query(xy, k=1)
        snap = (dist / 1000.0) / 4.5 * 60.0
        u_src = np.unique(gw)
        pos = {int(g): i for i, g in enumerate(u_src)}
        rows = np.array([pos[int(g)] for g in gw], dtype=np.int32)
        drive = {}
        for s, _ in self.SEASONS:
            mat = np.empty((len(u_src), len(self.u_dgw)), dtype=np.float32)
            for a in range(0, len(u_src), 40):
                b = min(a + 40, len(u_src))
                mat[a:b] = dijkstra(self.graphs[s], directed=False, indices=u_src[a:b])[:, self.u_dgw].astype(np.float32)
            drive[s] = mat[rows]
        n_d = len(self.douars_m)
        res = {s: (np.empty(n_d), np.empty(n_d, dtype=np.int64)) for s, _ in self.SEASONS}
        for i in range(n_d):
            dx, dy = self.d_xy[i]
            close = np.where(np.hypot(xy[:, 0] - dx, xy[:, 1] - dy) < 3000.0)[0]
            direct = {s: np.full(len(dest_m), np.inf) for s, _ in self.SEASONS}
            for f in close:
                w = self.access05.anisotropic_walk_minutes(dx, dy, xy[f, 0], xy[f, 1], self.dem, self.dem_t)
                for (s, _), val in zip(self.SEASONS, w):
                    direct[s][f] = val
            for s, mult in self.SEASONS:
                two = (drive[s][:, self.g_cols[i]] + snap[:, None] * mult + self.walk[s][i][None, :]).min(axis=1)
                tot = np.minimum(two, direct[s])
                b = int(np.argmin(tot))
                res[s][0][i] = tot[b]
                res[s][1][i] = b
        # Stage 05 monotonic guard
        res["winter_moderate"][0][:] = np.maximum(res["winter_moderate"][0], res["summer"][0])
        res["winter_severe"][0][:] = np.maximum(res["winter_severe"][0], res["winter_moderate"][0])
        return res


def school_road_bbox(communes_gdf: gpd.GeoDataFrame, province_name: str) -> tuple[float, float, float, float]:
    b = communes_gdf[communes_gdf["province"] == province_name].total_bounds
    return (float(b[0] - 0.30), float(b[1] - 0.25), float(b[2] + 0.30), float(b[3] + 0.25))


def build_official_school_access(
    schools_df: pd.DataFrame,
    communes_gdf: gpd.GeoDataFrame,
    douars_gdf: gpd.GeoDataFrame,
    access05,
    params: dict,
    m_crs: str,
    province_name: str,
    slug: str,
) -> dict:
    print("Step 3: Two-leg Stage 05 access to official schools (validation gate first)...")
    t0 = time.time()
    all_prov_douars = douars_gdf[douars_gdf["province_fr"] == province_name].copy().reset_index(drop=True)
    all_prov_douars["douar_code"] = all_prov_douars["douar_code"].astype(str)
    douars_m = all_prov_douars[all_prov_douars.geometry.notna()].to_crs(m_crs).copy().reset_index(drop=True)
    engine = TwoLegEngine(douars_m, access05, params, slug)

    fac = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac = fac[fac.geometry.notna()].copy()
    bbox = school_road_bbox(communes_gdf, province_name)
    fac_bbox = fac.cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
    ps_bbox = fac_bbox[fac_bbox["type"] == "primary_school"].copy()

    # Validation gate: same destinations as Stage 05 -> must reproduce douars_access_{slug} for located douars
    ref = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet")
    ref["douar_code"] = ref["douar_code"].astype(str)
    ref = ref.set_index("douar_code").loc[douars_m["douar_code"]]
    gate_res = engine.nearest(ps_bbox.to_crs(m_crs).reset_index(drop=True))
    gate = {}
    for s, _ in TwoLegEngine.SEASONS:
        ref_vals = ref[f"time_primary_school_{s}_min"].to_numpy()
        valid = np.isfinite(ref_vals)
        diff = np.abs(gate_res[s][0][valid] - ref_vals[valid])
        gate[s] = {"median_abs_diff_min": round(float(np.median(diff)), 4), "max_abs_diff_min": round(float(diff.max()), 4)}
        if np.median(diff) >= 0.05 or diff.max() >= 1.0:
            raise AssertionError(f"School engine validation gate failed ({s}): {gate[s]}")
    print("Validation gate vs Stage 05 primary_school times:", json.dumps(gate))

    # Destinations: located official province schools + located outside-province primary schools in road bbox
    loc_schools = schools_df[schools_df["lat"].notna() & schools_df["lon"].notna()].copy()
    off = gpd.GeoDataFrame(
        loc_schools[["school_id", "name"]].copy(),
        geometry=gpd.points_from_xy(loc_schools["lon"], loc_schools["lat"]), crs="EPSG:4326",
    )
    outside = ps_bbox[ps_bbox["province"] != province_name][["facility_id", "name", "geometry"]].rename(columns={"facility_id": "school_id"})
    dest = pd.concat([off, outside.to_crs("EPSG:4326")], ignore_index=True)
    dest = gpd.GeoDataFrame(dest, geometry="geometry", crs="EPSG:4326").to_crs(m_crs)
    res = engine.nearest(dest)

    nearest_ids = dest["school_id"].to_numpy()[res["winter_moderate"][1]]
    nearest_names = dest["name"].to_numpy()[res["winter_moderate"][1]]
    acc_loc = pd.DataFrame({
        "douar_code": douars_m["douar_code"],
        "time_primary_school_summer_min": np.round(res["summer"][0], 2),
        "time_primary_school_winter_moderate_min": np.round(res["winter_moderate"][0], 2),
        "time_primary_school_winter_severe_min": np.round(res["winter_severe"][0], 2),
        "nearest_primary_school_id": nearest_ids.astype(str),
        "nearest_primary_school_name": nearest_names.astype(str),
    })
    acc_loc["time_primary_school_winter_moderate_min"] = np.maximum(acc_loc["time_primary_school_winter_moderate_min"], acc_loc["time_primary_school_summer_min"])
    acc_loc["time_primary_school_winter_severe_min"] = np.maximum(acc_loc["time_primary_school_winter_severe_min"], acc_loc["time_primary_school_winter_moderate_min"])

    acc = all_prov_douars[["douar_code"]].merge(acc_loc, on="douar_code", how="left")
    acc.to_parquet(INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet", index=False)

    n_outside = int((~acc_loc["nearest_primary_school_id"].isin(set(loc_schools["school_id"]))).sum())
    nearest_conf = acc_loc["nearest_primary_school_id"].map(loc_schools.set_index("school_id")["confidence"]).fillna("outside_province_osm")
    print(f"Wrote douars_access_{slug}_official_schools.parquet ({len(acc)} rows, {len(acc_loc)} located) in {time.time() - t0:.1f}s; "
          f"{n_outside} douars nearest to an outside-province school")
    return {
        "validation_gate_vs_stage05_osm_schools": gate,
        f"destinations": {f"official_{slug}_located": int(len(off)), f"official_{slug}_unlocated": int(len(schools_df) - len(off)), "outside_province_osm_in_bbox": int(len(outside))},
        "douars_located": int(len(acc_loc)),
        "douars_unlocated": int(len(acc) - len(acc_loc)),
        "douars_nearest_outside_province": n_outside,
        "douars_by_nearest_school_confidence": nearest_conf.value_counts().to_dict(),
    }


# ---------------------------------------------------------------------------
# 4. Health Facility Capacity Table (no invented numbers)
# ---------------------------------------------------------------------------

CATEGORY_LABELS = {
    # Official labels from the legend inside essp_2025.xlsx
    "DR": "Dispensaire Rural",
    "CSR-1": "Centre de Santé Rural niveau1",
    "CSR-2": "Centre de Santé Rural niveau2",
    "CSU-1": "Centre de Santé Urbain niveau1",
    "CSU-2": "Centre de Santé Urbain niveau2",
    "CRSR": "Centre de Référence en Santé de Reproduction",
    "CDTMR": "Centre de Diagnostic et de Traitement des Maladies Respiratoires",
    "HP": "Hôpital Provincial (hospitals_2025.xlsx category)",
}


def _core_name(name: str) -> str:
    s = access05_norm(name)
    s = re.sub(r"\b(centre|de|sante|hopital|al|el|csu|csr|dr|cdtmr|crsr|hp|1|2)\b", " ", s)
    s = s.replace("mohammed", "mohamed")
    return " ".join(s.split())


def access05_norm(text: str) -> str:
    s = str(text or "").lower()
    for a, b in (("[éèêë]", "e"), ("[àâä]", "a"), ("[ïî]", "i"), ("[ôö]", "o"), ("[ùûü]", "u"), ("ç", "c")):
        s = re.sub(a, b, s)
    return " ".join(re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", s).split())


def build_health_capacity_table(m_crs: str, province_name: str, slug: str) -> pd.DataFrame:
    print(f"Step 4: Building health_facility_capacity_{slug}.csv (official categories, no invented beds/staff)...")
    fac = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac_h = fac[(fac["province"] == province_name) & (fac["type"].isin(["health_centre", "hospital"]))].copy()
    fac_h_m = fac_h[fac_h.geometry.notna()].to_crs(m_crs)
    fac_h["_geom_m"] = fac_h_m["geometry"].reindex(fac_h.index)
    fac_h = fac_h.reset_index(drop=True)

    hosp = pd.read_excel(RAW_DIR / "facilities" / "health" / "hospitals_2025.xlsx")
    hosp_cat = {access05_norm(n): c for n, c in zip(hosp["Etablissement hospitalier"], hosp["Catégorie"])}
    cat_re = re.compile(r"\((DR|CSR-1|CSR-2|CSU-1|CSU-2|CRSR|CDTMR|LSP)\)")

    rows = []
    for _, r in fac_h.iterrows():
        name, ftype, src = str(r["name"]), str(r["type"]), str(r["source"])
        official = src.startswith(("essp_2025", "msps_2025"))
        m = cat_re.search(name)
        if official and m:
            cat = m.group(1)
            note = f"official MSPS category from essp_2025.xlsx ({CATEGORY_LABELS.get(cat, cat)})"
        elif official and ftype == "hospital":
            key = access05_norm(name.replace("Hôpital", ""))
            cat = hosp_cat.get(key, "unknown")
            note = f"official MSPS category from hospitals_2025.xlsx ({CATEGORY_LABELS.get(cat, cat)})"
        elif re.match(r"^dr\b", access05_norm(name)):
            cat, note = "private_practice_osm", "OSM doctor's office (private practice), not a public health centre"
        elif "psychiatr" in access05_norm(name):
            cat, note = "specialised_hospital_osm", "OSM specialised (psychiatric) facility, no official category"
        else:
            cat, note = "unclassified_osm", "OSM/Healthsites point without official category"
        rows.append({
            "facility_id": str(r["facility_id"]),
            "name": name,
            "commune_code": str(r["commune_code"]),
            "facility_type": ftype,
            "category": cat,
            "beds": np.nan,
            "staff": np.nan,
            "source": "official" if official else "proxy",
            "capacity_note": note + "; beds/staff not published in any open source in data/raw",
            "stage05_supply_weight": float(r["supply"]),
            "possible_duplicate_of": "",
            "_geom": r["_geom_m"],
            "_core": _core_name(name),
        })

    # Flag likely duplicate points (same facility mapped by several sources), keeping official first
    df = pd.DataFrame(rows)
    order = df.sort_values("source", key=lambda s: s.map({"official": 0, "proxy": 1})).index
    for pos, i in enumerate(order):
        if df.at[i, "possible_duplicate_of"] or not df.at[i, "_core"] or df.at[i, "_geom"] is None or pd.isna(df.at[i, "_geom"]):
            continue
        for j in order[pos + 1:]:
            if df.at[j, "possible_duplicate_of"] or df.at[j, "source"] == "official" or df.at[j, "_geom"] is None or pd.isna(df.at[j, "_geom"]):
                continue
            if fuzz.ratio(df.at[i, "_core"], df.at[j, "_core"]) >= 85 and df.at[i, "_geom"].distance(df.at[j, "_geom"]) <= 1500.0:
                df.at[j, "possible_duplicate_of"] = df.at[i, "facility_id"]
    df = df.drop(columns=["_geom", "_core"])
    df.to_csv(INTERIM_DIR / f"health_facility_capacity_{slug}.csv", index=False, encoding="utf-8")

    # Category mapping: official labels + the relative weights Stage 05 already uses (no beds/staff invented)
    mapping = (df.groupby("category").agg(n_facilities=("facility_id", "size"),
                                          stage05_supply_weight=("stage05_supply_weight", "first")).reset_index())
    mapping["official_label"] = mapping["category"].map(CATEGORY_LABELS).fillna("not an official category")
    mapping["beds_norm"] = np.nan
    mapping["staff_norm"] = np.nan
    mapping["status"] = ("beds/staff norms are not available in data/raw; stage05_supply_weight is the existing "
                         "E2SFCA relative-capacity ASSUMPTION (DR 0.2, other centres 0.5, hospital 1.0)")
    mapping = mapping[["category", "official_label", "n_facilities", "stage05_supply_weight", "beds_norm", "staff_norm", "status"]]
    mapping.to_csv(INTERIM_DIR / f"health_capacity_category_mapping_{slug}.csv", index=False, encoding="utf-8")
    if slug == "chefchaouen":
        mapping.to_csv(INTERIM_DIR / "health_capacity_category_mapping.csv", index=False, encoding="utf-8")
    print(f"Wrote {len(df)} facilities: {df['category'].value_counts().to_dict()}; "
          f"{int((df['possible_duplicate_of'] != '').sum())} flagged as possible duplicates")
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 05c — Constraints, Official Schools & Health Capacity.")
    parser.add_argument("--province", required=True, help="Target province (e.g. Chefchaouen, Al Hoceima)")
    parser.add_argument("--sites", default=None, help="Optional path to candidate sites CSV/Parquet")
    args = parser.parse_args()

    province_name = args.province
    slug = _province_slug(province_name)
    t_start = time.time()
    params = load_parameters()
    m_crs = metric_crs()
    access05 = load_stage05()

    communes_gdf = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    douars_gdf = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")

    cons = build_candidate_site_constraints(communes_gdf, m_crs, province_name, slug, sites_override=args.sites)
    schools_df = geocode_official_primary_schools(communes_gdf, douars_gdf, access05, m_crs, province_name, slug)
    acc_meta = build_official_school_access(schools_df, communes_gdf, douars_gdf, access05, params, m_crs, province_name, slug)
    cap = build_health_capacity_table(m_crs, province_name, slug)

    meta = {
        "stage": "05c_constraints_and_official_schools",
        "province": province_name,
        "slug": slug,
        "constraints": {
            "sites": int(len(cons)),
            "in_protected_area_osm": int(cons["in_protected_area_osm"].sum()),
            "in_forest_osm": int(cons["in_forest_osm"].sum()),
            "near_river_100m": int(cons["near_river_100m"].sum()),
            "near_river_200m": int(cons["near_river_200m"].sum()),
            "flood_zone_100yr_jrc": int(cons["flood_zone_100yr_jrc"].fillna(0).sum()),
            "flood_zone_500yr_jrc": int(cons["flood_zone_500yr_jrc"].fillna(0).sum()),
        },
        "official_schools": {
            "n": int(len(schools_df)),
            "confidence": schools_df["confidence"].value_counts().to_dict(),
            "method": schools_df["geocode_method"].str.split(" ").str[0].value_counts().to_dict(),
        },
        "official_school_access": acc_meta,
        "health_capacity": {
            "n": int(len(cap)),
            "category": cap["category"].value_counts().to_dict(),
            "possible_duplicates": int((cap["possible_duplicate_of"] != "").sum()),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    (INTERIM_DIR / f"{slug}_05c_metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"All Stage 05c deliverables completed in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
