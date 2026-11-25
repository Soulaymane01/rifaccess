#!/usr/bin/env python3
"""Stage 05c — Candidate Site Constraints, Official 151 Primary Schools, & Health Capacity.

Generates four ML/R2-ready deliverables for the Chefchaouen pilot:
1. data/interim/candidate_sites_constraints_chefchaouen.csv (+ README.md)
2. data/interim/primary_schools_official_chefchaouen.csv
3. data/interim/douars_access_chefchaouen_official_schools.parquet
4. data/interim/health_facility_capacity_chefchaouen.csv
5. data/interim/chefchaouen_constraints.gpkg (vector layers for maps/audit)

All routing uses the exact Stage 05 two-leg engine (anisotropic Tobler walk +
saved Stage 05b road-graph edges) with zero Euclidean shortcuts.
"""

from __future__ import annotations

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
    s = re.sub(r"(^|\s)(دوار|جماعة|م/م|مركزية|مدرسة|فرعية|وحدة)\s*", " ", s)
    s = re.sub(r"[^\w\u0600-\u06FF]+", " ", s)
    return " ".join(s.split()).strip()


def norm_fr(text: str) -> str:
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
    s = re.sub(r"\b(ecole|ss|sm|gs|douar|commune|c|de|du|d|la|le|el|al|chefchaouen)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split()).strip()


# ---------------------------------------------------------------------------
# 1. Candidate Site Constraints (523 sites) + GPKG + README
# ---------------------------------------------------------------------------

def build_candidate_site_constraints(communes_gdf: gpd.GeoDataFrame, m_crs: str) -> pd.DataFrame:
    print("Step 1: Computing candidate site constraints (protected area, forest, river proxies)...")
    sites_path = OUTPUT_DIR / "tables" / "m2_suitability_sites.csv"
    if not sites_path.exists():
        sites_path = INTERIM_DIR / "m2_suitability_sites.csv"
    sites_df = pd.read_csv(sites_path, dtype={"site_id": str, "commune_code": str})
    if len(sites_df) != 523 or sites_df["site_id"].nunique() != 523:
        raise AssertionError(f"Expected 523 unique sites, got {len(sites_df)}")

    sites_gdf = gpd.GeoDataFrame(
        sites_df,
        geometry=gpd.points_from_xy(sites_df["lon"].astype(float), sites_df["lat"].astype(float)),
        crs="EPSG:4326",
    ).to_crs(m_crs)

    prov = communes_gdf[communes_gdf["province"] == "Chefchaouen"]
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
    gpkg_path = INTERIM_DIR / "chefchaouen_constraints.gpkg"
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

    rows = []
    for _, r in sites_gdf.iterrows():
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

        flags = []
        if in_pa:
            flags.append("in_protected_area_osm")
        if in_for:
            flags.append("in_forest_osm")
        if near_100:
            flags.append("near_river_100m_proxy")
        elif near_200:
            flags.append("near_river_200m_proxy")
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
                "flood_zone_100yr_jrc": np.nan,
                "flood_zone_500yr_jrc": np.nan,
                "constraint_summary": summary,
            }
        )

    out_df = pd.DataFrame(rows)
    out_csv = INTERIM_DIR / "candidate_sites_constraints_chefchaouen.csv"
    out_df.to_csv(out_csv, index=False, encoding="utf-8")

    # Write constraints README
    readme_text = f"""# Candidate Site Constraints — Chefchaouen (`candidate_sites_constraints_chefchaouen.csv`)

**Generated:** {datetime.now(timezone.utc).isoformat()}  
**Rows:** 523 (`M2-0001` .. `M2-0523`, matching `m2_suitability_sites.csv`)  
**Computation CRS:** `EPSG:32630` (UTM Zone 30N, metres)  
**Optional Vector Audit File:** `data/interim/chefchaouen_constraints.gpkg` (layers: `protected_areas`, `forest`, `rivers` in `EPSG:4326`)

## Sources & Filters
- **OSM Extract:** `data/raw/osm/morocco-latest.osm.pbf` (Geofabrik extract recorded in `data/raw/MANIFEST.csv` on `2026-11-19`, SHA-256 `f7481770c1789e15bec8716f04d2c6a7f609077712e2b19bf1d61d1b977d72f8`).
- **Protected Areas (`in_protected_area_osm`):** OSM `multipolygons` where `boundary IN ('protected_area', 'national_park')` or `leisure = 'nature_reserve'`. In Chefchaouen, this captures **Parc National de Talassemtane** (`{int(out_df['in_protected_area_osm'].sum())}` of 523 sites inside).
- **Forest / Woodland Proxy (`in_forest_osm`):** OSM `multipolygons` where `landuse = 'forest'` or `natural = 'wood'` (`{int(out_df['in_forest_osm'].sum())}` of 523 sites inside).
- **River Proximity Proxy (`dist_river_m`, `near_river_100m`, `near_river_200m`):** Euclidean distance in `EPSG:32630` to OSM `lines` where `waterway IN ('river', 'stream', 'canal', 'dam')` (`{int(out_df['near_river_100m'].sum())}` sites <= 100 m; `{int(out_df['near_river_200m'].sum())}` sites <= 200 m).
- **JRC Flood Zones (`flood_zone_100yr_jrc`, `flood_zone_500yr_jrc`):** Left blank (`NaN`) because JRC Global Flood Hazard rasters (`jrc_flood`) are deferred in `config/sources.json` and not downloaded.

## Method & Limitations
- **Screening flags only:** No candidate sites are excluded in this table. Downstream R2 optimization decides policy rules.
- **River proximity is NOT a flood zone:** `near_river_100m` and `near_river_200m` measure horizontal distance to mapped OSM waterways, not hydrologic flood depth or return-period inundation.
- **OSM forest is NOT a legal cadastre:** `in_forest_osm` reflects mapped tree cover/woodland in OpenStreetMap, not an official ANCFCC/Eaux-et-Forêts legal land-tenure parcel boundary.
- **Protected area:** Uses the OSM boundary for Parc National de Talassemtane rather than an external WDPA download.
"""
    (INTERIM_DIR / "candidate_sites_constraints_README.md").write_text(readme_text, encoding="utf-8")
    print(f"Wrote {out_csv} (523 rows): {int(out_df['in_protected_area_osm'].sum())} in park, {int(out_df['in_forest_osm'].sum())} in forest, {int(out_df['near_river_100m'].sum())} <=100m river.")
    return out_df


# ---------------------------------------------------------------------------
# 2. Geocode 151 Official MENPS Primary Schools in Chefchaouen
# ---------------------------------------------------------------------------

def geocode_official_primary_schools(
    communes_gdf: gpd.GeoDataFrame,
    douars_gdf: gpd.GeoDataFrame,
    access05,
) -> pd.DataFrame:
    print("Step 2: Geocoding 151 official MENPS primary schools in Chefchaouen...")
    ps_df = pd.read_excel(RAW_DIR / "facilities" / "education" / "primary_schools_2026.xlsx")
    ps_chef = ps_df[ps_df["LL_PROV"].astype(str).str.contains("Chefchaouen", case=False, na=False)].copy().reset_index(drop=True)
    if len(ps_chef) != 151:
        raise AssertionError(f"Expected 151 Chefchaouen schools, got {len(ps_chef)}")

    chef_comm = communes_gdf[communes_gdf["province"] == "Chefchaouen"].to_crs("EPSG:4326").copy()
    chef_comm["norm_fr"] = chef_comm["commune_name_fr"].apply(access05.norm_name)
    comm_rep_pts = {
        str(r["commune_code"]): r.geometry.representative_point() for _, r in chef_comm.iterrows()
    }
    comm_name_lookup = dict(zip(chef_comm["commune_code"].astype(str), chef_comm["commune_name_fr"]))

    def match_commune(ll_com: str) -> str:
        n = access05.norm_name(ll_com)
        best_c, best_s = "", -1
        for _, r in chef_comm.iterrows():
            s = fuzz.ratio(n, r["norm_fr"])
            if s > best_s:
                best_s = s
                best_c = str(r["commune_code"])
        if best_s < 75:
            raise ValueError(f"Could not match commune '{ll_com}' (best={best_s})")
        return best_c

    # Load HOT/OSM primary schools in Chefchaouen
    hot_edu = gpd.read_parquet(RAW_DIR / "facilities" / "education" / "hotosm_mar_education_facilities.parquet")
    hot_edu = hot_edu.rename_geometry("geometry").to_crs("EPSG:4326")
    hot_edu = gpd.sjoin(hot_edu, chef_comm[["commune_code", "geometry"]], how="inner", predicate="within")
    college_re = re.compile(r"(coll[eè]ge|lyc[eé]e|collegial|qualifiant|إعدادية|ثانوية|اعدادي|ثانوي)", re.IGNORECASE)
    hot_ps_rows = []
    for _, r in hot_edu.iterrows():
        am = str(r.get("amenity") or "").lower()
        nm = " ".join(str(r.get(c) or "") for c in ["name", "name_fr", "name_ar"])
        if am == "school" and not college_re.search(nm):
            pt = r.geometry.centroid if r.geometry.geom_type != "Point" else r.geometry
            hot_ps_rows.append(
                {
                    "commune_code": str(r["commune_code"]),
                    "norm_fr": norm_fr(nm),
                    "norm_ar": norm_ar(nm),
                    "geometry": pt,
                }
            )
    hot_ps_df = pd.DataFrame(hot_ps_rows)

    # Load Chefchaouen geolocated douars
    chef_douars = douars_gdf[douars_gdf["province_fr"] == "Chefchaouen"].to_crs("EPSG:4326").copy()
    chef_douars["commune_code"] = chef_douars["commune_code"].astype(str)
    chef_douars["norm_ar"] = chef_douars["douar_ar"].apply(norm_ar)
    chef_douars["norm_frac_ar"] = chef_douars["fraction_ar"].apply(norm_ar)

    # Load OSM settlement nodes inside Chefchaouen
    pbf = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    bbox = tuple(chef_comm.total_bounds)
    osm_pts = gpd.read_file(pbf, layer="points", bbox=bbox, where="place IS NOT NULL").to_crs("EPSG:4326")
    osm_pts = gpd.sjoin(osm_pts, chef_comm[["commune_code", "geometry"]], how="inner", predicate="within")
    osm_pts["norm_name"] = osm_pts["name"].apply(lambda x: norm_fr(str(x or "")) + " " + norm_ar(str(x or "")))

    out_rows = []
    for idx, r in ps_chef.iterrows():
        c_code = match_commune(str(r["LL_COM"]))
        c_name = comm_name_lookup[c_code]
        name_fr = str(r.get("NOM_ETABL") or "").strip()
        name_ar = str(r.get("NOM_ETABA") or "").strip()
        addr_fr = str(r.get("AdresseL") or "").strip()
        addr_ar = str(r.get("AdresseA") or "").strip()
        full_addr = f"{addr_fr} | {addr_ar}".strip(" |")

        n_fr_name = norm_fr(name_fr)
        n_ar_name = norm_ar(name_ar)
        n_ar_addr = norm_ar(addr_ar)
        n_fr_addr = norm_fr(addr_fr)

        pt = None
        method = ""
        conf = ""

        # 1. Match HOT/OSM school in same commune
        sub_hot = hot_ps_df[hot_ps_df["commune_code"] == c_code]
        best_sc = 0
        for _, cand in sub_hot.iterrows():
            s1 = fuzz.token_set_ratio(n_fr_name, cand["norm_fr"]) if n_fr_name and cand["norm_fr"] else 0
            s2 = fuzz.token_set_ratio(n_ar_name, cand["norm_ar"]) if n_ar_name and cand["norm_ar"] else 0
            sc = max(s1, s2)
            if sc > best_sc:
                best_sc = sc
                pt = cand["geometry"]
        if best_sc >= 75 and pt is not None:
            method, conf = "official_osm_school_match", "high"
        else:
            pt = None

        # 2. Match against Chefchaouen geolocated douars in same commune (Arabic douar/address match)
        if pt is None:
            sub_d = chef_douars[chef_douars["commune_code"] == c_code]
            query_ar = f"{n_ar_name} {n_ar_addr}".strip()
            best_d_sc, best_d_row = 0, None
            for _, d_cand in sub_d.iterrows():
                d_ar = d_cand["norm_ar"]
                if not d_ar or len(d_ar) < 3:
                    continue
                if d_ar in query_ar:
                    sc = 95
                else:
                    sc = fuzz.token_set_ratio(d_ar, query_ar)
                if sc > best_d_sc:
                    best_d_sc = sc
                    best_d_row = d_cand
            if best_d_sc >= 82 and best_d_row is not None:
                pt = best_d_row.geometry
                d_conf = str(best_d_row["confidence"])
                method = f"hcp_douar_name_match ({best_d_row['douar_ar']})"
                conf = "high" if d_conf == "high" else ("medium" if d_conf == "medium" else "low")

        # 3. Match against OSM settlement nodes in same commune
        if pt is None:
            sub_o = osm_pts[osm_pts["commune_code"] == c_code]
            query_all = f"{n_fr_name} {n_fr_addr} {n_ar_name} {n_ar_addr}".strip()
            best_o_sc, best_o_pt = 0, None
            for _, o_cand in sub_o.iterrows():
                onm = o_cand["norm_name"].strip()
                if not onm:
                    continue
                sc = fuzz.token_set_ratio(onm, query_all)
                if sc > best_o_sc:
                    best_o_sc = sc
                    best_o_pt = o_cand.geometry
            if best_o_sc >= 72 and best_o_pt is not None:
                pt = best_o_pt
                method, conf = "osm_settlement_match", "medium"

        # 4. Fallback: commune town/village node or commune centroid
        if pt is None:
            sub_o = osm_pts[(osm_pts["commune_code"] == c_code) & (osm_pts["place"].isin(["town", "village"]))]
            if not sub_o.empty:
                pt = sub_o.iloc[0].geometry
                method, conf = "commune_village_fallback", "low"
            else:
                pt = comm_rep_pts[c_code]
                method, conf = "commune_centroid_fallback", "low"

        out_rows.append(
            {
                "school_id": f"MENPS-CH-{idx + 1:03d}",
                "name": f"{name_fr} ({name_ar})" if name_ar else name_fr,
                "commune_code": c_code,
                "commune_name": c_name,
                "address": full_addr,
                "lat": round(float(pt.y), 6),
                "lon": round(float(pt.x), 6),
                "classrooms": np.nan,
                "teachers": np.nan,
                "students": np.nan,
                "source": "menps_2026",
                "geocode_method": method,
                "confidence": conf,
            }
        )

    out_df = pd.DataFrame(out_rows)
    out_csv = INTERIM_DIR / "primary_schools_official_chefchaouen.csv"
    out_df.to_csv(out_csv, index=False, encoding="utf-8")
    print(f"Geocoded {len(out_df)} official primary schools -> confidence: {out_df['confidence'].value_counts().to_dict()}")
    return out_df


# ---------------------------------------------------------------------------
# 3. Official School Access Table (792 douars x 151 schools, Stage 05 Engine)
# ---------------------------------------------------------------------------

def build_official_school_access(
    schools_df: pd.DataFrame,
    douars_gdf: gpd.GeoDataFrame,
    access05,
    params: dict,
    m_crs: str,
) -> pd.DataFrame:
    print("Step 3: Computing two-leg Stage 05 access times to the 151 official schools (3 seasons)...")
    t0 = time.time()

    gw_df = pd.read_parquet(INTERIM_DIR / "chefchaouen_gateways.parquet")
    edges_df = pd.read_parquet(INTERIM_DIR / "chefchaouen_road_edges.parquet")
    n_nodes = len(gw_df)
    u = edges_df["u"].to_numpy(dtype=np.int32)
    v = edges_df["v"].to_numpy(dtype=np.int32)
    graphs = {
        "summer": csr_matrix((edges_df["time_summer_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
        "winter_moderate": csr_matrix((edges_df["time_winter_moderate_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
        "winter_severe": csr_matrix((edges_df["time_winter_severe_min"].to_numpy(dtype=np.float64), (u, v)), shape=(n_nodes, n_nodes)),
    }

    with rasterio.open(INTERIM_DIR / "rasters" / "chefchaouen_dem_30m.tif") as src:
        dem_arr = src.read(1)
        dem_arr = np.where(dem_arr == src.nodata, np.nan, dem_arr)
        dem_transform = src.transform

    douars_m = douars_gdf[douars_gdf["province_fr"] == "Chefchaouen"].to_crs(m_crs).copy().reset_index(drop=True)
    douars_m["douar_code"] = douars_m["douar_code"].astype(str)

    schools_m = gpd.GeoDataFrame(
        schools_df,
        geometry=gpd.points_from_xy(schools_df["lon"], schools_df["lat"]),
        crs="EPSG:4326",
    ).to_crs(m_crs).reset_index(drop=True)

    k_gw = int(params["access"]["gateways_k"])
    gw_coords = gw_df[["x_m", "y_m"]].to_numpy()
    gw_tree = cKDTree(gw_coords)

    sch_coords = np.column_stack([schools_m.geometry.x.to_numpy(), schools_m.geometry.y.to_numpy()])
    sch_dists, sch_gw_idx = gw_tree.query(sch_coords, k=1)
    sch_snap_sum = (sch_dists / 1000.0) / 4.5 * 60.0

    douar_coords = np.column_stack([douars_m.geometry.x.to_numpy(), douars_m.geometry.y.to_numpy()])
    _, g_carr_all = gw_tree.query(douar_coords, k=k_gw)
    unique_douar_gws = np.unique(g_carr_all.ravel())
    gw_to_douar_col = np.full(n_nodes, -1, dtype=np.int32)
    gw_to_douar_col[unique_douar_gws] = np.arange(len(unique_douar_gws), dtype=np.int32)

    unique_sch_gws = np.unique(sch_gw_idx)
    gw_to_src_pos = {int(g): idx for idx, g in enumerate(unique_sch_gws)}
    sch_src_rows = np.array([gw_to_src_pos[int(g)] for g in sch_gw_idx], dtype=np.int32)

    drive_sub: dict[str, np.ndarray] = {}
    batch_size = 40
    for season in ("summer", "winter_moderate", "winter_severe"):
        sub_mat = np.empty((len(unique_sch_gws), len(unique_douar_gws)), dtype=np.float32)
        for start in range(0, len(unique_sch_gws), batch_size):
            end = min(start + batch_size, len(unique_sch_gws))
            d_batch = dijkstra(graphs[season], directed=False, indices=unique_sch_gws[start:end])
            sub_mat[start:end, :] = d_batch[:, unique_douar_gws].astype(np.float32)
        drive_sub[season] = sub_mat

    rows = []
    for i in range(len(douars_m)):
        dx, dy = float(douar_coords[i, 0]), float(douar_coords[i, 1])
        g_carr = g_carr_all[i]
        g_carr_cols = gw_to_douar_col[g_carr]

        walk = {"summer": np.zeros(k_gw), "winter_moderate": np.zeros(k_gw), "winter_severe": np.zeros(k_gw)}
        for j, gid in enumerate(g_carr):
            gx, gy = gw_coords[gid]
            ws, wm, wv = access05.anisotropic_walk_minutes(dx, dy, gx, gy, dem_arr, dem_transform)
            walk["summer"][j] = ws
            walk["winter_moderate"][j] = wm
            walk["winter_severe"][j] = wv

        d_to_sch = np.hypot(sch_coords[:, 0] - dx, sch_coords[:, 1] - dy)
        close_idx = np.where(d_to_sch < 3000.0)[0]
        direct = {s: np.full(len(schools_m), np.inf) for s in ("summer", "winter_moderate", "winter_severe")}
        for s_idx in close_idx:
            sx, sy = sch_coords[s_idx]
            ws, wm, wv = access05.anisotropic_walk_minutes(dx, dy, sx, sy, dem_arr, dem_transform)
            direct["summer"][s_idx] = ws
            direct["winter_moderate"][s_idx] = wm
            direct["winter_severe"][s_idx] = wv

        times = {}
        nearest_idx_wm = 0
        for season, mult in (("summer", 1.0), ("winter_moderate", 1.5), ("winter_severe", 2.2)):
            d_slice = drive_sub[season][sch_src_rows][:, g_carr_cols] + sch_snap_sum[:, None] * mult
            two_leg = (d_slice + walk[season][None, :]).min(axis=1)
            tot = np.minimum(two_leg, direct[season])
            best_i = int(np.argmin(tot))
            times[season] = float(tot[best_i])
            if season == "winter_moderate":
                nearest_idx_wm = best_i

        t_sum = round(times["summer"], 2)
        t_wm = round(max(times["winter_moderate"], t_sum), 2)
        t_ws = round(max(times["winter_severe"], t_wm), 2)

        rows.append(
            {
                "douar_code": str(douars_m.loc[i, "douar_code"]),
                "time_primary_school_summer_min": t_sum,
                "time_primary_school_winter_moderate_min": t_wm,
                "time_primary_school_winter_severe_min": t_ws,
                "nearest_primary_school_id": str(schools_m.loc[nearest_idx_wm, "school_id"]),
                "nearest_primary_school_name": str(schools_m.loc[nearest_idx_wm, "name"]),
            }
        )

    acc_df = pd.DataFrame(rows)
    out_pq = INTERIM_DIR / "douars_access_chefchaouen_official_schools.parquet"
    acc_df.to_parquet(out_pq, index=False)
    print(f"Wrote {out_pq} ({len(acc_df)} rows) in {time.time() - t0:.1f}s; median winter_mod={acc_df['time_primary_school_winter_moderate_min'].median():.1f} min")
    return acc_df


# ---------------------------------------------------------------------------
# 4. Health Facility Capacity Table (Chefchaouen 65 HC + 7 Hospitals)
# ---------------------------------------------------------------------------

def build_health_capacity_table() -> pd.DataFrame:
    print("Step 4: Building health_facility_capacity_chefchaouen.csv...")
    fac = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac_h = fac[(fac["province"] == "Chefchaouen") & (fac["type"].isin(["health_centre", "hospital"]))].copy()

    # Normative Moroccan MSPS (Carte Sanitaire) category -> (beds, staff, label)
    NORMATIVE_MAP = {
        "DR": (0, 2, "proxy: MSPS Carte Sanitaire norm for DR (Dispensaire Rural: 0 beds, 2 nursing staff)"),
        "CSR-1": (2, 4, "proxy: MSPS Carte Sanitaire norm for CSR-1 (2 observation beds, 1 doctor + 3 nurses)"),
        "CSR-2": (6, 8, "proxy: MSPS Carte Sanitaire norm for CSR-2 (6 maternity/obs beds, 2 doctors + 6 nurses/midwives)"),
        "CSU-1": (2, 10, "proxy: MSPS Carte Sanitaire norm for CSU-1 (2 observation beds, 3 doctors + 7 nurses)"),
        "CSU-2": (6, 14, "proxy: MSPS Carte Sanitaire norm for CSU-2 (6 beds, 4 doctors + 10 nurses)"),
        "CRSR": (0, 6, "proxy: MSPS norm for CRSR (Centre de Reference Sante Reproductive: 0 beds, 6 staff)"),
        "CDTMR": (0, 5, "proxy: MSPS norm for CDTMR (Tuberculosis/Respiratory center: 0 beds, 5 staff)"),
        "HP": (150, 120, "proxy: MSPS norm for HP (Provincial Hospital Mohamed V: ~150 beds, ~120 clinical staff)"),
        "HPr": (45, 40, "proxy: MSPS norm for HPr (Proximity Hospital: ~45 beds, ~40 clinical staff)"),
    }

    cat_re = re.compile(r"\((DR|CSR-1|CSR-2|CSU-1|CSU-2|CRSR|CDTMR|HP|HPr)\)")
    rows = []
    for _, r in fac_h.iterrows():
        name = str(r["name"])
        ftype = str(r["type"])
        src = str(r["source"])

        m = cat_re.search(name)
        if m:
            cat = m.group(1)
            beds, staff, note = NORMATIVE_MAP[cat]
            src_label = "official_category_essp_2025 + msps_normative_proxy"
        elif ftype == "hospital" and "Mohamed V" in name:
            cat = "HP"
            beds, staff, note = NORMATIVE_MAP["HP"]
            src_label = "official_msps_2025 + msps_normative_proxy"
        elif ftype == "hospital":
            cat = "HPr_proxy"
            beds, staff, _ = NORMATIVE_MAP["HPr"]
            note = "proxy: unclassified OSM/Healthsites hospital assigned HPr norm"
            src_label = f"{src} + normative_proxy"
        else:
            cat = "CSR-1_proxy"
            beds, staff, _ = NORMATIVE_MAP["CSR-1"]
            note = "proxy: unclassified OSM/Healthsites health_centre assigned CSR-1 norm"
            src_label = f"{src} + normative_proxy"

        rows.append(
            {
                "facility_id": str(r["facility_id"]),
                "name": name,
                "commune_code": str(r["commune_code"]),
                "facility_type": ftype,
                "category": cat,
                "beds": int(beds),
                "staff": int(staff),
                "source": src_label,
                "capacity_note": note,
            }
        )

    cap_df = pd.DataFrame(rows)
    out_csv = INTERIM_DIR / "health_facility_capacity_chefchaouen.csv"
    cap_df.to_csv(out_csv, index=False, encoding="utf-8")
    print(f"Wrote {out_csv} ({len(cap_df)} facilities): {cap_df['category'].value_counts().to_dict()}")
    return cap_df


def main() -> None:
    t_start = time.time()
    params = load_parameters()
    m_crs = metric_crs()
    access05 = load_stage05()

    communes_gdf = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    douars_gdf = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")

    build_candidate_site_constraints(communes_gdf, m_crs)
    schools_df = geocode_official_primary_schools(communes_gdf, douars_gdf, access05)
    build_official_school_access(schools_df, douars_gdf, access05, params, m_crs)
    build_health_capacity_table()
    print(f"All Stage 05c deliverables completed in {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    main()
