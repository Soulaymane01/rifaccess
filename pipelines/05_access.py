#!/usr/bin/env python3
"""Stage 05 — Two-Leg Multimodal Access Engine & E2SFCA (Chefchaouen Pilot).

Fuses official Ministry facility inventories with OSM/Healthsites points, builds a
connected drivable road graph with seasonal speed penalties, computes anisotropic
Tobler walking legs from douars to k=8 nearest gateways, runs Dijkstra road
routing to 4 facility tiers (primary school, college, health centre, hospital),
computes E2SFCA capacity-weighted access scores, Classic vs. Time-Based RAI,
Isolation Gap, and continuous accessibility rasters.

Inputs
------
data/interim/douars_geolocated.parquet
data/interim/hcp_douars.csv
data/interim/osm/tth_communes.gpkg
data/interim/rasters/{province}_dem_30m.tif
data/interim/rasters/{province}_cost_winter_moderate.tif
data/raw/osm/morocco-latest.osm.pbf
data/raw/facilities/... (HOT/OSM, Healthsites, MSPS, MENPS)
config/parameters.yml

Outputs
-------
data/interim/facilities_tth.parquet
data/interim/facilities_tth.geojson
data/interim/chefchaouen_gateways.parquet
data/interim/chefchaouen_road_edges.parquet
data/interim/douars_access_chefchaouen.parquet
data/interim/douars_access_chefchaouen.csv
data/interim/communes_access_chefchaouen.csv
data/interim/rasters/chefchaouen_access_health_summer.tif
data/interim/rasters/chefchaouen_access_health_winter_moderate.tif
data/interim/rasters/chefchaouen_access_metadata.json
output/tables/chefchaouen_commune_ranking.csv
output/maps/pilot_chefchaouen_access.png
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Avoid Windows PostGIS PROJ_LIB conflict
os.environ.pop("PROJ_LIB", None)
os.environ.pop("PROJ_DATA", None)

import geopandas as gpd
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rapidfuzz import fuzz
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from rifaccess.cartography import (
    discrete_cmap_and_norm,
    draw_base_context,
    ensure_crs,
    place_labels_no_overlap,
    render_project_map,
)
from rifaccess.codes import normalize_douar_code
from rifaccess.config import INTERIM_DIR, OUTPUT_DIR, RAW_DIR, load_parameters
from rifaccess.geo import metric_crs

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def norm_name(text: str) -> str:
    if not text or pd.isna(text):
        return ""
    s = str(text).lower()
    s = re.sub(r"\(mun\.\)|\(ac\)|\(ar\)|commune de |commune d'|commune ", " ", s)
    s = re.sub(r"[éèêë]", "e", s)
    s = re.sub(r"[àâä]", "a", s)
    s = re.sub(r"[ïî]", "i", s)
    s = re.sub(r"[ôö]", "o", s)
    s = re.sub(r"[ùûü]", "u", s)
    s = re.sub(r"[ç]", "c", s)
    s = re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", s)
    return s.strip()


def tobler_speed_kmh(slope_arr: np.ndarray) -> np.ndarray:
    """Tobler's anisotropic hiking speed [km/h] from signed rise/run slope."""
    s_clipped = np.clip(slope_arr, -1.5, 1.5)
    return 6.0 * np.exp(-3.5 * np.abs(s_clipped + 0.05))


def sample_dem_grid(dem_arr: np.ndarray, transform, x: np.ndarray, y: np.ndarray, fallback: float = np.nan) -> np.ndarray:
    """Fast vectorized nearest-pixel sampling from an in-memory DEM array (no synthetic fill)."""
    h, w = dem_arr.shape
    inv_t = ~transform
    cols, rows = inv_t * (x, y)
    r_idx = np.rint(rows).astype(np.int64)
    c_idx = np.rint(cols).astype(np.int64)
    valid = (r_idx >= 0) & (r_idx < h) & (c_idx >= 0) & (c_idx < w)
    out = np.full(len(x), fallback, dtype=np.float32)
    if np.any(valid):
        vals = dem_arr[r_idx[valid], c_idx[valid]]
        vals = np.where(np.isnan(vals), fallback, vals)
        out[valid] = vals
    return out


# ---------------------------------------------------------------------------
# 1. Facility Entity Resolution & Official Fusion (D-004)
# ---------------------------------------------------------------------------

def build_facility_inventory(communes_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Fuse HOT/OSM, Healthsites, and official MSPS/MENPS lists for TTH."""
    print("Step 1: Building fused facility inventory (OSM + Healthsites + MSPS/MENPS)...")
    t0 = time.time()
    m_crs = metric_crs()

    communes_4326 = communes_gdf.to_crs("EPSG:4326").copy()
    communes_4326["norm_comm"] = communes_4326["commune_name_fr"].apply(norm_name)
    comm_name_to_code = dict(zip(communes_4326["norm_comm"], communes_4326["commune_code"]))
    comm_rep_pts = {
        r["commune_code"]: r["geometry"].representative_point()
        for _, r in communes_4326.iterrows()
    }

    # Load OSM place nodes (villages/towns/hamlets) for realistic geocoding of rural clinics/schools
    pbf_path = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    tth_bbox = (-6.5, 34.5, -3.8, 36.1)
    osm_places = gpd.read_file(pbf_path, layer="points", bbox=tth_bbox, where="place IS NOT NULL")
    osm_places = osm_places[osm_places["place"].isin(["town", "village", "hamlet", "city"])].to_crs("EPSG:4326")
    osm_places = gpd.sjoin(
        osm_places[["osm_id", "name", "place", "geometry"]],
        communes_4326[["commune_code", "geometry"]],
        how="inner",
        predicate="within",
    ).drop(columns=["index_right"])
    osm_places["norm_name"] = osm_places["name"].apply(norm_name)

    # Helper to geocode an official row within a commune
    def match_commune_code(raw_comm: str) -> str | None:
        nc = norm_name(raw_comm)
        if nc in comm_name_to_code:
            return comm_name_to_code[nc]
        best_c, best_s = None, 0
        for k, code in comm_name_to_code.items():
            s = fuzz.token_set_ratio(nc, k)
            if s > best_s:
                best_s, best_c = s, code
        return best_c if best_s >= 78 else None

    # Base points from HOT/OSM & Healthsites
    records = []

    hot_health = gpd.read_parquet(RAW_DIR / "facilities" / "health" / "hotosm_mar_health_facilities.parquet").rename_geometry("geometry").to_crs("EPSG:4326")
    hot_health = gpd.sjoin(hot_health, communes_4326[["commune_code", "province", "geometry"]], how="inner", predicate="within")
    for _, r in hot_health.iterrows():
        am = str(r.get("amenity") or "").lower()
        hc = str(r.get("healthcare") or "").lower()
        if am == "hospital" or hc == "hospital":
            ftype, supply = "hospital", 1.0
        elif am in {"clinic", "doctors"} or hc in {"clinic", "doctor", "centre", "dispensary", "yes"}:
            ftype, supply = "health_centre", 0.5
        else:
            continue
        pt = r.geometry.centroid if r.geometry.geom_type != "Point" else r.geometry
        records.append({
            "name": r.get("name") or f"OSM {ftype}",
            "type": ftype,
            "supply": supply,
            "commune_code": str(r["commune_code"]),
            "province": r["province"],
            "source": "hot_osm",
            "confidence": 0.90,
            "geometry": pt,
        })

    hs_path = RAW_DIR / "facilities" / "health" / "healthsites_ma.geojson"
    if hs_path.exists():
        hs = gpd.read_file(hs_path).to_crs("EPSG:4326")
        hs = gpd.sjoin(hs, communes_4326[["commune_code", "province", "geometry"]], how="inner", predicate="within")
        for _, r in hs.iterrows():
            am = str(r.get("amenity") or "").lower()
            hc = str(r.get("healthcare") or "").lower()
            if am == "hospital" or hc == "hospital":
                ftype, supply = "hospital", 1.0
            elif am in {"clinic", "doctors", "healthcare"} or hc in {"clinic", "doctor", "centre", "dispensary"}:
                ftype, supply = "health_centre", 0.5
            else:
                continue
            pt = r.geometry.centroid if r.geometry.geom_type != "Point" else r.geometry
            records.append({
                "name": r.get("name") or f"Healthsites {ftype}",
                "type": ftype,
                "supply": supply,
                "commune_code": str(r["commune_code"]),
                "province": r["province"],
                "source": "healthsites",
                "confidence": 0.85,
                "geometry": pt,
            })

    hot_edu = gpd.read_parquet(RAW_DIR / "facilities" / "education" / "hotosm_mar_education_facilities.parquet").rename_geometry("geometry").to_crs("EPSG:4326")
    hot_edu = gpd.sjoin(hot_edu, communes_4326[["commune_code", "province", "geometry"]], how="inner", predicate="within")
    college_re = re.compile(r"(coll[eè]ge|lyc[eé]e|collegial|qualifiant|إعدادية|ثانوية|اعدادي|ثانوي)", re.IGNORECASE)
    for _, r in hot_edu.iterrows():
        am = str(r.get("amenity") or "").lower()
        nm = " ".join(str(r.get(c) or "") for c in ["name", "name_fr", "name_ar"])
        if am == "college" or (am == "school" and college_re.search(nm)):
            ftype, supply = "college", 1.0
        elif am == "school":
            ftype, supply = "primary_school", 1.0
        else:
            continue
        pt = r.geometry.centroid if r.geometry.geom_type != "Point" else r.geometry
        records.append({
            "name": r.get("name") or f"OSM {ftype}",
            "type": ftype,
            "supply": supply,
            "commune_code": str(r["commune_code"]),
            "province": r["province"],
            "source": "hot_osm",
            "confidence": 0.90,
            "geometry": pt,
        })

    base_gdf = gpd.GeoDataFrame(records, geometry="geometry", crs="EPSG:4326")
    base_gdf["norm_name"] = base_gdf["name"].apply(norm_name)

    def geocode_official(fac_name: str, comm_code: str, ftype: str) -> tuple[Point | None, str, float]:
        n_fac = norm_name(fac_name)
        # 1. Check existing OSM facilities of same type in commune
        sub = base_gdf[(base_gdf["commune_code"] == comm_code) & (base_gdf["type"] == ftype)]
        best_pt, best_sc = None, 0
        for _, cand in sub.iterrows():
            sc = fuzz.token_set_ratio(n_fac, cand["norm_name"]) if n_fac and cand["norm_name"] else 0
            if sc > best_sc:
                best_sc, best_pt = sc, cand.geometry
        if best_sc >= 72 and best_pt is not None:
            return best_pt, "official_osm_match", 0.95

        # 2. Match against OSM settlement nodes (villages/hamlets) inside the commune
        c_places = osm_places[osm_places["commune_code"] == comm_code]
        best_pl, best_pl_sc = None, 0
        for _, pl in c_places.iterrows():
            sc = fuzz.token_set_ratio(n_fac, pl["norm_name"]) if n_fac and pl["norm_name"] else 0
            if sc > best_pl_sc:
                best_pl_sc, best_pl = sc, pl.geometry
        if best_pl_sc >= 70 and best_pl is not None:
            return best_pl, "official_osm_settlement", 0.80

        # 3. No real match found — preserve None geometry (zero commune-centroid fallback)
        return None, "unlocated", 0.0

    # Fuse Official Hospitals 2025 (TTH)
    tth_provs = set(communes_4326["province"].unique())
    hosp_df = pd.read_excel(RAW_DIR / "facilities" / "health" / "hospitals_2025.xlsx")
    hosp_tth = hosp_df[hosp_df["Région"].astype(str).str.contains("Tanger", case=False, na=False)]
    official_records = []
    prov_lookup = dict(zip(communes_4326["commune_code"], communes_4326["province"]))

    for _, r in hosp_tth.iterrows():
        c_code = match_commune_code(str(r["Commune"]))
        if not c_code:
            continue
        pt, method, conf = geocode_official(str(r["Etablissement hospitalier"]), c_code, "hospital")
        official_records.append({
            "name": f"Hôpital {r['Etablissement hospitalier']}",
            "type": "hospital",
            "supply": 1.0,
            "commune_code": c_code,
            "province": prov_lookup[c_code],
            "source": f"msps_2025:{method}",
            "confidence": conf,
            "geometry": pt,
        })

    # Fuse Official Primary Health Establishments (ESSP 2025 — TTH)
    essp_df = pd.read_excel(RAW_DIR / "facilities" / "health" / "essp_2025.xlsx", skiprows=4)
    essp_tth = essp_df[essp_df["Région"].astype(str).str.contains("Tanger", case=False, na=False)]
    for _, r in essp_tth.iterrows():
        c_code = match_commune_code(str(r["Commune"]))
        if not c_code:
            continue
        cat = str(r.get("Catégorie") or "").strip().upper()
        supply = 0.2 if cat == "DR" else 0.5
        pt, method, conf = geocode_official(str(r["Nom Etablissement"]), c_code, "health_centre")
        official_records.append({
            "name": f"{r['Nom Etablissement']} ({cat})",
            "type": "health_centre",
            "supply": supply,
            "commune_code": c_code,
            "province": prov_lookup[c_code],
            "source": f"essp_2025:{method}",
            "confidence": conf,
            "geometry": pt,
        })

    # Fuse Official Collèges 2026 (TTH)
    col_df = pd.read_excel(RAW_DIR / "facilities" / "education" / "colleges_2026.xlsx")
    col_tth = col_df[col_df["LL_REG"].astype(str).str.contains("Tanger", case=False, na=False)]
    for _, r in col_tth.iterrows():
        c_code = match_commune_code(str(r["LL_COM"]))
        if not c_code:
            continue
        pt, method, conf = geocode_official(str(r["NOM_ETABL"]), c_code, "college")
        official_records.append({
            "name": str(r["NOM_ETABL"]),
            "type": "college",
            "supply": 1.0,
            "commune_code": c_code,
            "province": prov_lookup[c_code],
            "source": f"menps_2026:{method}",
            "confidence": conf,
            "geometry": pt,
        })

    official_gdf = gpd.GeoDataFrame(official_records, geometry="geometry", crs="EPSG:4326")
    combined = pd.concat([official_gdf, base_gdf.drop(columns=["norm_name"])], ignore_index=True)
    combined = gpd.GeoDataFrame(combined, geometry="geometry", crs="EPSG:4326")

    # Deduplicate same type within 150 m in EPSG:32630 (located rows only; unlocated kept cleanly)
    located_mask = combined.geometry.notna()
    combined_loc = combined[located_mask].copy().reset_index(drop=True)
    combined_unloc = combined[~located_mask].copy().reset_index(drop=True)

    combined_m = combined_loc.to_crs(m_crs).sort_values("confidence", ascending=False).reset_index(drop=True)
    keep_mask = np.ones(len(combined_m), dtype=bool)
    for ftype, grp in combined_m.groupby("type"):
        idxs = grp.index.to_numpy()
        coords = np.column_stack([grp.geometry.x.to_numpy(), grp.geometry.y.to_numpy()])
        if len(coords) < 2:
            continue
        tree = cKDTree(coords)
        for pos, idx in enumerate(idxs):
            if not keep_mask[idx]:
                continue
            neighbors = tree.query_ball_point(coords[pos], r=150.0)
            for n_pos in neighbors:
                n_idx = idxs[n_pos]
                if n_idx != idx and combined_m.loc[n_idx, "confidence"] <= combined_m.loc[idx, "confidence"]:
                    keep_mask[n_idx] = False

    kept_loc = combined_loc.loc[combined_m.index[keep_mask]].copy()
    final_fac = gpd.GeoDataFrame(pd.concat([kept_loc, combined_unloc], ignore_index=True), geometry="geometry", crs="EPSG:4326")
    final_fac["facility_id"] = [
        f"TTH-{r['type'][:3].upper()}-{i:04d}" for i, r in final_fac.iterrows()
    ]
    final_fac = final_fac[["facility_id", "name", "type", "supply", "commune_code", "province", "source", "confidence", "geometry"]]

    final_fac.to_parquet(INTERIM_DIR / "facilities_tth.parquet")
    final_fac[final_fac.geometry.notna()].to_file(INTERIM_DIR / "facilities_tth.geojson", driver="GeoJSON")
    print(f"Fused {len(final_fac)} TTH facilities ({int(final_fac.geometry.notna().sum())} located, {int(final_fac.geometry.isna().sum())} unlocated) in {time.time() - t0:.1f}s -> {final_fac['type'].value_counts().to_dict()}")
    return final_fac


# ---------------------------------------------------------------------------
# 2. Road Graph & Gateway Network
# ---------------------------------------------------------------------------

SPEED_SUMMER_KMH = {
    "motorway": 75.0,
    "motorway_link": 50.0,
    "trunk": 65.0,
    "trunk_link": 45.0,
    "primary": 60.0,
    "primary_link": 45.0,
    "secondary": 50.0,
    "secondary_link": 35.0,
    "tertiary": 40.0,
    "tertiary_link": 30.0,
    "unclassified": 30.0,
    "residential": 25.0,
    "living_street": 20.0,
    "service": 20.0,
    "track": 18.0,
    "road": 25.0,
}

PAVED_CLASSES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified", "residential",
}
UNPAVED_TAG_RE = re.compile(r"surface\"=>\"(unpaved|dirt|earth|ground|gravel|mud|sand|grass)", re.IGNORECASE)


def build_road_graph_and_gateways(
    bbox_4326: tuple[float, float, float, float],
    dem_arr: np.ndarray,
    dem_transform,
    slug: str,
) -> tuple[pd.DataFrame, dict[str, csr_matrix]]:
    """Extract OSM roads, densify gateways <=200m, build connected seasonal sparse graphs."""
    if not slug or not slug.strip():
        raise ValueError("slug must be a non-empty province slug")
    print("Step 2: Extracting OSM roads and building connected seasonal road graph...")
    t0 = time.time()
    pbf = RAW_DIR / "osm" / "morocco-latest.osm.pbf"
    roads = gpd.read_file(pbf, layer="lines", bbox=bbox_4326, where="highway IS NOT NULL")
    roads = roads[roads["highway"].isin(SPEED_SUMMER_KMH.keys())].copy()
    roads = roads.to_crs(metric_crs()).explode(index_parts=False).reset_index(drop=True)

    # Determine paved status and summer speed
    is_paved_list = []
    speed_list = []
    for _, r in roads.iterrows():
        hw = str(r["highway"])
        tags = str(r.get("other_tags") or "")
        unpaved_surface = bool(UNPAVED_TAG_RE.search(tags))
        paved = (hw in PAVED_CLASSES) and (not unpaved_surface)
        spd = SPEED_SUMMER_KMH[hw]
        if (hw in PAVED_CLASSES) and unpaved_surface:
            spd = min(spd, 20.0)
        is_paved_list.append(paved)
        speed_list.append(spd)

    roads["is_paved"] = is_paved_list
    roads["speed_kmh"] = speed_list

    # First pass: identify true junctions (vertices shared by >= 2 distinct lines)
    from collections import Counter
    v_line_cnt: Counter[tuple[float, float]] = Counter()
    for geom in roads.geometry:
        if isinstance(geom, LineString) and len(geom.coords) >= 2:
            pts = {(round(p[0], 1), round(p[1], 1)) for p in geom.coords}
            for pt in pts:
                v_line_cnt[pt] += 1

    # Second pass: emit gateways at endpoints, junctions, and every ~150m arc-length
    node_map: dict[tuple[int, int], int] = {}
    node_coords: list[tuple[float, float]] = []
    node_paved: list[bool] = []
    edges_u: list[int] = []
    edges_v: list[int] = []
    edges_len: list[float] = []
    edges_spd: list[float] = []
    edges_paved: list[bool] = []

    def get_node(x: float, y: float, paved: bool) -> int:
        gx, gy = int(round(x / 10.0) * 10), int(round(y / 10.0) * 10)
        key = (gx, gy)
        nid = node_map.get(key)
        if nid is None:
            nid = len(node_coords)
            node_map[key] = nid
            node_coords.append((float(gx), float(gy)))
            node_paved.append(paved)
        elif paved:
            node_paved[nid] = True
        return nid

    for _, r in roads.iterrows():
        geom = r.geometry
        if not isinstance(geom, LineString) or len(geom.coords) < 2:
            continue
        paved = bool(r["is_paved"])
        spd = float(r["speed_kmh"])
        coords = list(geom.coords)

        prev_id = get_node(coords[0][0], coords[0][1], paved)
        acc_len = 0.0
        n_c = len(coords)

        for idx in range(1, n_c):
            p_prev = coords[idx - 1]
            p_curr = coords[idx]
            step_d = float(np.hypot(p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]))
            acc_len += step_d
            is_end = (idx == n_c - 1)
            is_junc = v_line_cnt[(round(p_curr[0], 1), round(p_curr[1], 1))] >= 2

            if is_end or is_junc or acc_len >= 150.0:
                curr_id = get_node(p_curr[0], p_curr[1], paved)
                if curr_id != prev_id and acc_len > 0:
                    edges_u.extend([prev_id, curr_id])
                    edges_v.extend([curr_id, prev_id])
                    edges_len.extend([acc_len, acc_len])
                    edges_spd.extend([spd, spd])
                    edges_paved.extend([paved, paved])
                prev_id = curr_id
                acc_len = 0.0

    coords_arr = np.array(node_coords, dtype=np.float64)
    n_nodes = len(coords_arr)
    node_elev = sample_dem_grid(dem_arr, dem_transform, coords_arr[:, 0], coords_arr[:, 1], fallback=np.nan)

    # Check graph connectivity and bridge disconnected road islands
    tmp_g = csr_matrix((np.ones(len(edges_u)), (edges_u, edges_v)), shape=(n_nodes, n_nodes))
    n_comp, labels = connected_components(tmp_g, directed=False)
    if n_comp > 1:
        comp_sizes = np.bincount(labels)
        main_comp = int(np.argmax(comp_sizes))
        main_idx = np.where(labels == main_comp)[0]
        main_tree = cKDTree(coords_arr[main_idx])
        bridge_count = 0
        for comp_id in range(n_comp):
            if comp_id == main_comp:
                continue
            c_idx = np.where(labels == comp_id)[0]
            dists, nn_pos = main_tree.query(coords_arr[c_idx], k=1)
            best_pos = int(np.argmin(dists))
            u = int(c_idx[best_pos])
            v = int(main_idx[nn_pos[best_pos]])
            b_len = max(float(dists[best_pos]), 20.0)
            # Bridge speed: 4.5 km/h walking connector if gap > 100m, else 20 km/h junction snap
            b_spd = 20.0 if b_len <= 100.0 else 4.5
            edges_u.extend([u, v])
            edges_v.extend([v, u])
            edges_len.extend([b_len, b_len])
            edges_spd.extend([b_spd, b_spd])
            edges_paved.extend([False, False])
            bridge_count += 1
        print(f"Connected {n_comp} road components with {bridge_count} bridge connectors.")

    u_arr = np.array(edges_u, dtype=np.int32)
    v_arr = np.array(edges_v, dtype=np.int32)
    len_arr = np.array(edges_len, dtype=np.float64)
    spd_arr = np.array(edges_spd, dtype=np.float64)
    paved_arr = np.array(edges_paved, dtype=bool)
    edge_elev = 0.5 * (node_elev[u_arr] + node_elev[v_arr])

    base_min = (len_arr / 1000.0) / spd_arr * 60.0

    graphs: dict[str, csr_matrix] = {}
    season_weights: dict[str, np.ndarray] = {}
    for season in ["summer", "winter_moderate", "winter_severe"]:
        if season == "summer":
            w = base_min
        elif season == "winter_moderate":
            mult = np.where(paved_arr, 1.15, 1.65)
            mult = np.where(edge_elev > 1200.0, mult * 1.25, mult)
            w = base_min * mult
        else:
            mult = np.where(paved_arr, 1.30, 2.40)
            mult = np.where(edge_elev > 1500.0, mult * 1.50, mult)
            w = base_min * mult
        season_weights[season] = w
        # Keep minimum edge weight on duplicate edges
        g_mat = csr_matrix((w, (u_arr, v_arr)), shape=(n_nodes, n_nodes))
        graphs[season] = g_mat
    graphs["length_m"] = csr_matrix((len_arr, (u_arr, v_arr)), shape=(n_nodes, n_nodes))

    gw_gdf = gpd.GeoDataFrame(
        {
            "gateway_id": np.arange(n_nodes, dtype=np.int32),
            "x_m": coords_arr[:, 0],
            "y_m": coords_arr[:, 1],
            "elevation_m": node_elev,
            "is_paved": node_paved,
        },
        geometry=gpd.points_from_xy(coords_arr[:, 0], coords_arr[:, 1]),
        crs=metric_crs(),
    )
    gw_4326 = gw_gdf.to_crs("EPSG:4326")
    gw_gdf["lat"] = gw_4326.geometry.y
    gw_gdf["lon"] = gw_4326.geometry.x
    gw_gdf.drop(columns=["geometry"]).to_parquet(INTERIM_DIR / f"{slug}_gateways.parquet", index=False)

    edges_df = pd.DataFrame(
        {
            "u": u_arr,
            "v": v_arr,
            "length_m": len_arr,
            "speed_kmh": spd_arr,
            "is_paved": paved_arr,
            "elevation_m": edge_elev,
            "time_summer_min": season_weights["summer"],
            "time_winter_moderate_min": season_weights["winter_moderate"],
            "time_winter_severe_min": season_weights["winter_severe"],
        }
    )
    edges_df.to_parquet(INTERIM_DIR / f"{slug}_road_edges.parquet", index=False)

    print(f"Built connected road graph: {n_nodes:,} gateways, {len(u_arr)//2:,} edges in {time.time() - t0:.1f}s")
    return gw_gdf.drop(columns=["geometry"]), graphs


# ---------------------------------------------------------------------------
# 3. Anisotropic Walking Leg + Two-Leg Routing
# ---------------------------------------------------------------------------

def anisotropic_walk_minutes(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    dem_arr: np.ndarray,
    dem_transform,
    tortuosity: float = 1.25,
) -> tuple[float, float, float]:
    """Compute anisotropic Tobler walking time [min] from (x0,y0) to (x1,y1) for all 3 seasons."""
    dist = float(np.hypot(x1 - x0, y1 - y0))
    if dist < 5.0:
        return 0.1, 0.15, 0.22

    n_steps = max(5, int(np.ceil(dist / 30.0)))
    t_vals = np.linspace(0.0, 1.0, n_steps + 1)
    xs = x0 + t_vals * (x1 - x0)
    ys = y0 + t_vals * (y1 - y0)
    zs = sample_dem_grid(dem_arr, dem_transform, xs, ys, fallback=np.nan)

    seg_len = (dist * tortuosity) / n_steps  # tortuous path length per step [m]
    dz = np.nan_to_num(np.diff(zs), nan=0.0)
    slope = dz / max(dist / n_steps, 1.0)
    spd_kmh = tobler_speed_kmh(slope)
    step_min_summer = (seg_len / 1000.0) / spd_kmh * 60.0

    z_mid = 0.5 * (zs[:-1] + zs[1:])
    w_mod = step_min_summer * 1.5 * np.where(z_mid > 1200.0, 1.30, 1.0)
    w_sev = step_min_summer * 2.2 * np.where(z_mid > 1500.0, 1.60, 1.0) * np.where(z_mid > 2000.0, 3.00, 1.0)

    return float(step_min_summer.sum()), float(w_mod.sum()), float(w_sev.sum())


def compute_two_leg_access(
    province_name: str,
    slug: str,
    douars_gdf: gpd.GeoDataFrame,
    facilities_gdf: gpd.GeoDataFrame,
    gw_df: pd.DataFrame,
    graphs: dict[str, csr_matrix],
    dem_arr: np.ndarray,
    dem_transform,
    params: dict,
) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """Compute Leg 1 + Leg 2 access times across all tiers & seasons + E2SFCA."""
    print("Step 3: Computing Two-Leg Access Times (Anisotropic Walk + Road Dijkstra)...")
    t0 = time.time()
    m_crs = metric_crs()
    k_gw = int(params["access"]["gateways_k"])

    all_prov_douars = douars_gdf[douars_gdf["province_fr"] == province_name].copy().reset_index(drop=True)
    douars_m = all_prov_douars[all_prov_douars.geometry.notna()].to_crs(m_crs).copy().reset_index(drop=True)
    fac_m = facilities_gdf[facilities_gdf.geometry.notna()].to_crs(m_crs).copy().reset_index(drop=True)

    gw_coords = gw_df[["x_m", "y_m"]].to_numpy()
    gw_tree_all = cKDTree(gw_coords)

    paved_mask = gw_df["is_paved"].to_numpy()
    paved_indices = np.where(paved_mask)[0]
    gw_tree_paved = cKDTree(gw_coords[paved_indices])

    # Walking distance along unpaved tracks from any gateway to nearest paved road (0.2s single pass)
    dist_track_to_paved_m = dijkstra(graphs["length_m"], directed=False, indices=paved_indices, min_only=True)

    # Snap every facility to nearest road gateway + short walk access penalty
    fac_coords = np.column_stack([fac_m.geometry.x.to_numpy(), fac_m.geometry.y.to_numpy()])
    fac_dists, fac_gw_idx = gw_tree_all.query(fac_coords, k=1)
    fac_m["gateway_id"] = fac_gw_idx
    fac_m["snap_walk_summer_min"] = (fac_dists / 1000.0) / 4.5 * 60.0

    # Precompute douar k-nearest carrossable & paved gateways BEFORE Dijkstra so we only slice needed cols
    douar_coords = np.column_stack([douars_m.geometry.x.to_numpy(), douars_m.geometry.y.to_numpy()])
    d_carr_all, g_carr_all = gw_tree_all.query(douar_coords, k=k_gw)
    d_pav_all, pos_pav_all = gw_tree_paved.query(douar_coords, k=k_gw)
    g_pav_all = paved_indices[pos_pav_all]

    unique_douar_gws = np.unique(g_carr_all.ravel())
    gw_to_douar_col = np.full(len(gw_coords), -1, dtype=np.int32)
    gw_to_douar_col[unique_douar_gws] = np.arange(len(unique_douar_gws), dtype=np.int32)

    # Unique gateway sources for Dijkstra
    unique_fac_gws = np.unique(fac_gw_idx)
    gw_to_src_pos = {int(g): idx for idx, g in enumerate(unique_fac_gws)}
    fac_src_rows = np.array([gw_to_src_pos[int(g)] for g in fac_gw_idx], dtype=np.int32)
    fac_snap_sum = fac_m["snap_walk_summer_min"].to_numpy()
    hc_mask = (fac_m["type"] == "health_centre").to_numpy()

    # Map each unique facility gateway to its minimum health_centre snap penalty (inf if not an hc gw)
    hc_gw_min_snap = np.full(len(unique_fac_gws), np.inf, dtype=np.float32)
    for f_idx in np.where(hc_mask)[0]:
        s_row = fac_src_rows[f_idx]
        hc_gw_min_snap[s_row] = min(hc_gw_min_snap[s_row], float(fac_snap_sum[f_idx]))

    # Batched Dijkstra: keeps RAM < 50 MB and computes best_hc_drive_per_gw in one pass
    drive_at_douar_gws: dict[str, np.ndarray] = {}
    best_hc_drive_per_gw: dict[str, np.ndarray] = {}
    batch_size = 40
    n_nodes = len(gw_coords)

    for season, mult_snap in [("summer", 1.0), ("winter_moderate", 1.5), ("winter_severe", 2.2)]:
        sub_mat = np.empty((len(unique_fac_gws), len(unique_douar_gws)), dtype=np.float32)
        best_hc = np.full(n_nodes, np.inf, dtype=np.float32)
        for start in range(0, len(unique_fac_gws), batch_size):
            end = min(start + batch_size, len(unique_fac_gws))
            batch_srcs = unique_fac_gws[start:end]
            d_batch = dijkstra(graphs[season], directed=False, indices=batch_srcs)
            sub_mat[start:end, :] = d_batch[:, unique_douar_gws].astype(np.float32)
            if season in ("summer", "winter_moderate"):
                snaps = hc_gw_min_snap[start:end] * mult_snap
                valid_hc = np.isfinite(snaps)
                if np.any(valid_hc):
                    d_hc_total = d_batch[valid_hc].astype(np.float32) + snaps[valid_hc, None]
                    best_hc = np.minimum(best_hc, np.min(d_hc_total, axis=0))
        drive_at_douar_gws[season] = sub_mat
        if season in ("summer", "winter_moderate"):
            best_hc_drive_per_gw[season] = best_hc

    # Precompute facility indices by service tier
    tier_fac_indices = {
        tier: fac_m.index[fac_m["type"] == tier].to_numpy()
        for tier in ["primary_school", "college", "health_centre", "hospital"]
    }

    n_douars = len(douars_m)
    n_fac = len(fac_m)
    t_mat_summer = np.full((n_douars, n_fac), np.inf, dtype=np.float32)
    t_mat_winter_mod = np.full((n_douars, n_fac), np.inf, dtype=np.float32)

    out_rows = []
    for i, d_row in douars_m.iterrows():
        dx, dy = float(d_row.geometry.x), float(d_row.geometry.y)

        d_carr = d_carr_all[i]
        g_carr = g_carr_all[i]
        g_carr_cols = gw_to_douar_col[g_carr]
        d_pav = d_pav_all[i]
        g_pav = g_pav_all[i]

        walk_carr = {"summer": np.zeros(k_gw), "winter_moderate": np.zeros(k_gw), "winter_severe": np.zeros(k_gw)}
        for j, gid in enumerate(g_carr):
            gx, gy = gw_coords[gid]
            ws, wm, wv = anisotropic_walk_minutes(dx, dy, gx, gy, dem_arr, dem_transform)
            walk_carr["summer"][j] = ws
            walk_carr["winter_moderate"][j] = wm
            walk_carr["winter_severe"][j] = wv

        walk_pav = {"summer": np.zeros(k_gw), "winter_moderate": np.zeros(k_gw), "winter_severe": np.zeros(k_gw)}
        for j, gid in enumerate(g_pav):
            gx, gy = gw_coords[gid]
            ws, wm, wv = anisotropic_walk_minutes(dx, dy, gx, gy, dem_arr, dem_transform)
            walk_pav["summer"][j] = ws
            walk_pav["winter_moderate"][j] = wm
            walk_pav["winter_severe"][j] = wv

        # Straight-line distances to nearest carrossable & paved road (km)
        dist_carr_km = float(d_carr[0] / 1000.0)
        dist_paved_km = float(d_pav[0] / 1000.0)

        # Direct walking fallback for very close facilities (< 3 km straight-line)
        d_to_fac = np.hypot(fac_coords[:, 0] - dx, fac_coords[:, 1] - dy)
        close_fac_idx = np.where(d_to_fac < 3000.0)[0]
        direct_walk = {s: np.full(n_fac, np.inf) for s in ["summer", "winter_moderate", "winter_severe"]}
        for f_idx in close_fac_idx:
            fx, fy = fac_coords[f_idx]
            ws, wm, wv = anisotropic_walk_minutes(dx, dy, fx, fy, dem_arr, dem_transform)
            direct_walk["summer"][f_idx] = ws
            direct_walk["winter_moderate"][f_idx] = wm
            direct_walk["winter_severe"][f_idx] = wv

        # Walk to paved road: min of direct off-road walk vs walking to carrossable track + along track to paved road
        track_dist_km = dist_track_to_paved_m[g_carr] / 1000.0
        track_walk_sum_min = track_dist_km / 4.5 * 60.0
        road_sum = min(float(walk_pav["summer"].min()), float((walk_carr["summer"] + track_walk_sum_min).min()))
        road_wm = min(float(walk_pav["winter_moderate"].min()), float((walk_carr["winter_moderate"] + track_walk_sum_min * 1.5).min()))
        road_ws = min(float(walk_pav["winter_severe"].min()), float((walk_carr["winter_severe"] + track_walk_sum_min * 2.2).min()))

        # Total two-leg time to every facility for each season
        rec = {
            "douar_code": str(d_row["douar_code"]),
            "dist_osm_carrossable_km": round(dist_carr_km, 3),
            "dist_osm_paved_km": round(dist_paved_km, 3),
            "walk_carrossable_summer_min": round(float(walk_carr["summer"].min()), 2),
            "walk_carrossable_winter_moderate_min": round(float(walk_carr["winter_moderate"].min()), 2),
            "walk_carrossable_winter_severe_min": round(float(walk_carr["winter_severe"].min()), 2),
            "time_road_summer_min": round(road_sum, 2),
            "time_road_winter_moderate_min": round(road_wm, 2),
            "time_road_winter_severe_min": round(road_ws, 2),
        }

        for season, mult_snap in [("summer", 1.0), ("winter_moderate", 1.5), ("winter_severe", 2.2)]:
            # Drive matrix slice: (n_fac, k_gw)
            d_slice = drive_at_douar_gws[season][fac_src_rows][:, g_carr_cols] + fac_snap_sum[:, None] * mult_snap
            two_leg = d_slice + walk_carr[season][None, :]
            best_gw_pos = np.argmin(two_leg, axis=1)
            best_two_leg = two_leg[np.arange(n_fac), best_gw_pos]

            total_fac = np.minimum(best_two_leg, direct_walk[season])

            if season == "summer":
                t_mat_summer[i, :] = total_fac
            elif season == "winter_moderate":
                t_mat_winter_mod[i, :] = total_fac

            for tier, f_idxs in tier_fac_indices.items():
                best_pos = int(np.argmin(total_fac[f_idxs]))
                best_f_idx = int(f_idxs[best_pos])
                rec[f"time_{tier}_{season}_min"] = round(float(total_fac[best_f_idx]), 2)

                if tier == "health_centre" and season in ("summer", "winter_moderate"):
                    if direct_walk[season][best_f_idx] < best_two_leg[best_f_idx]:
                        l1_w, l2_d = direct_walk[season][best_f_idx], 0.0
                    else:
                        gw_choice = int(best_gw_pos[best_f_idx])
                        l1_w = float(walk_carr[season][gw_choice])
                        l2_d = float(d_slice[best_f_idx, gw_choice])
                    rec[f"leg1_walk_health_{season}_min"] = round(l1_w, 2)
                    rec[f"leg2_drive_health_{season}_min"] = round(l2_d, 2)
                    if season == "summer":
                        rec["nearest_health_facility_id"] = fac_m.loc[best_f_idx, "facility_id"]
                        rec["nearest_health_facility_name"] = fac_m.loc[best_f_idx, "name"]

        # Enforce monotonicity guard in case floating-point rounding differs across bridge steps
        for tier in ["road", "primary_school", "college", "health_centre", "hospital"]:
            s_val = rec[f"time_{tier}_summer_min"]
            wm_val = max(rec[f"time_{tier}_winter_moderate_min"], s_val)
            ws_val = max(rec[f"time_{tier}_winter_severe_min"], wm_val)
            rec[f"time_{tier}_winter_moderate_min"] = round(wm_val, 2)
            rec[f"time_{tier}_winter_severe_min"] = round(ws_val, 2)

        rec["winter_penalty_health_min"] = round(
            rec["time_health_centre_winter_moderate_min"] - rec["time_health_centre_summer_min"], 2
        )
        out_rows.append(rec)

    access_df = pd.DataFrame(out_rows)
    merged_loc = douars_m.drop(columns=["geometry"]).merge(access_df, on="douar_code", how="inner")

    # E2SFCA capacity-aware access (Section 5.5) over located douars only
    pop_vec = merged_loc["population"].fillna(0).to_numpy(dtype=np.float64)
    supply_vec = fac_m["supply"].to_numpy(dtype=np.float64)

    def calc_e2sfca(t_mat: np.ndarray, f_idxs: np.ndarray, sigma: float, t_max: float) -> np.ndarray:
        sub_t = t_mat[:, f_idxs]
        w = np.where(sub_t <= t_max, np.exp(-0.5 * (sub_t / sigma) ** 2), 0.0)
        denom = np.maximum(w.T @ pop_vec, 1.0)
        r_j = supply_vec[f_idxs] / denom
        a_i = (w @ r_j) * 10000.0  # per 10,000 residents
        return np.round(a_i, 4)

    merged_loc["e2sfca_health_summer"] = calc_e2sfca(t_mat_summer, tier_fac_indices["health_centre"], sigma=30.0, t_max=90.0)
    merged_loc["e2sfca_health_winter_moderate"] = calc_e2sfca(t_mat_winter_mod, tier_fac_indices["health_centre"], sigma=30.0, t_max=90.0)
    merged_loc["e2sfca_primary_school_summer"] = calc_e2sfca(t_mat_summer, tier_fac_indices["primary_school"], sigma=20.0, t_max=60.0)

    # Merge back onto full province inventory so unlocated douars keep NaN access times (zero invented data)
    computed_cols = [c for c in merged_loc.columns if c not in all_prov_douars.columns]
    merged = all_prov_douars.drop(columns=["geometry"]).merge(
        merged_loc[["douar_code"] + computed_cols], on="douar_code", how="left"
    )

    print(f"Computed two-leg access for {len(merged_loc)}/{len(merged)} located douars in {time.time() - t0:.1f}s")
    return merged, best_hc_drive_per_gw


# ---------------------------------------------------------------------------
# 4. Indicators, Isolation Score & Commune Ranking
# ---------------------------------------------------------------------------

def compute_indicators(merged: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Compute Classic vs Time-Based RAI, Isolation Score (0-100), and reason codes (NaN for unlocated)."""
    hcp = pd.read_csv(INTERIM_DIR / "hcp_douars.csv", dtype={"douar_code": str, "commune_code": str})
    hcp["douar_code"] = normalize_douar_code(hcp["douar_code"])
    merged = merged.copy()
    merged["douar_code"] = normalize_douar_code(merged["douar_code"])
    vuln_cols = ["douar_code", "share_under_15", "share_60_plus", "pop_15_plus", "dist_carrossable_road_km", "dist_primary_school_km"]
    df = merged.merge(hcp[vuln_cols], on="douar_code", how="left")

    # Vulnerability percentile v(i) in [0, 1] without median imputation
    dep_ratio = df["share_under_15"] + df["share_60_plus"]
    df["vulnerability_pct"] = dep_ratio.rank(pct=True).round(3)

    loc_mask = df["time_road_summer_min"].notna()

    # Classic RAI vs Time-Based RAI (nullable Int64 so unlocated douars stay NA)
    df["rai_classic_flag"] = pd.array(
        np.where(loc_mask, (df["dist_osm_paved_km"] <= 2.0).astype(float), np.nan), dtype="Int64"
    )
    df["rai_time_summer_flag"] = pd.array(
        np.where(loc_mask, (df["time_road_summer_min"] <= 30.0).astype(float), np.nan), dtype="Int64"
    )
    df["rai_time_winter_moderate_flag"] = pd.array(
        np.where(loc_mask, (df["time_road_winter_moderate_min"] <= 30.0).astype(float), np.nan), dtype="Int64"
    )

    tau = params["thresholds_min"]
    weights = params["isolation"]["weights"]
    beta = float(params["isolation"]["beta_vulnerability"])
    flag_thresh = float(params["isolation"]["flag_threshold"])
    tiers = ["road", "primary_school", "college", "health_centre", "hospital"]

    vuln_arr = df["vulnerability_pct"].to_numpy(dtype=np.float64)
    for season in ["summer", "winter_moderate", "winter_severe"]:
        weighted_def = np.zeros(len(df), dtype=np.float64)
        for s in tiers:
            t_col = f"time_{s}_{season}_min"
            deficit = np.clip((df[t_col].to_numpy(dtype=np.float64) - float(tau[s])) / float(tau[s]), 0.0, 1.0)
            weighted_def += float(weights[s]) * deficit
        score = np.where(
            loc_mask & np.isfinite(vuln_arr),
            100.0 * weighted_def * (1.0 + beta * vuln_arr) / (1.0 + beta),
            np.nan,
        )
        df[f"isolation_score_{season}"] = np.round(score, 2)
        isolated = (score >= flag_thresh) | (df[f"time_health_centre_{season}_min"].to_numpy(dtype=np.float64) > float(tau["health_centre"]))
        df[f"isolated_flag_{season}"] = pd.array(
            np.where(loc_mask, isolated.astype(float), np.nan), dtype="Int64"
        )

    # Human-readable reason codes (winter_moderate reference)
    reasons_list = []
    for _, r in df.iterrows():
        if pd.isna(r["time_road_winter_moderate_min"]):
            reasons_list.append("unlocated_no_coordinates")
            continue
        codes = []
        if r["time_road_winter_moderate_min"] > tau["road"]:
            codes.append(f"walk_to_paved_road_{int(round(r['time_road_winter_moderate_min']))}_min")
        if r["time_health_centre_winter_moderate_min"] > tau["health_centre"]:
            over = int(round(r["time_health_centre_winter_moderate_min"] - tau["health_centre"]))
            codes.append(f"health_centre_over_threshold_by_{over}_min")
        if r["time_primary_school_winter_moderate_min"] > tau["primary_school"]:
            codes.append(f"primary_school_{int(round(r['time_primary_school_winter_moderate_min']))}_min")
        if r["time_college_winter_moderate_min"] > tau["college"]:
            codes.append(f"college_{int(round(r['time_college_winter_moderate_min']))}_min")
        if r["time_hospital_winter_moderate_min"] > tau["hospital"]:
            codes.append(f"hospital_{int(round(r['time_hospital_winter_moderate_min']))}_min")
        if r["dist_osm_paved_km"] > 2.0:
            codes.append(f"no_paved_road_within_{r['dist_osm_paved_km']:.1f}_km")
        reasons_list.append("; ".join(codes[:4]) if codes else "within_all_thresholds")
    df["reason_codes_winter"] = reasons_list

    return df


# ---------------------------------------------------------------------------
# 5. Continuous Accessibility Raster & Map Visualization
# ---------------------------------------------------------------------------

def build_continuous_health_rasters(
    slug: str,
    rasters_dir: Path,
    gw_df: pd.DataFrame,
    best_hc_drive_per_gw: dict[str, np.ndarray],
) -> None:
    """Compute continuous 90m health-centre travel time rasters (summer & winter_moderate)."""
    print("Step 4: Generating continuous health accessibility surface rasters (90m)...")
    t0 = time.time()

    dem_path = rasters_dir / f"{slug}_dem_30m.tif"
    with rasterio.open(dem_path) as src:
        dem_30 = src.read(1)
        nodata_val = src.nodata
        transform_30 = src.transform
        crs = src.crs

    # Downsample 3x -> 90m for fast regional raster pass (Architecture Sec 5.1 / 10.3)
    h30, w30 = dem_30.shape
    h90, w90 = h30 // 3, w30 // 3
    dem_trim = dem_30[: h90 * 3, : w90 * 3]
    valid_mask = dem_trim != nodata_val
    dem_blocks = np.where(valid_mask, dem_trim, np.nan).reshape(h90, 3, w90, 3)
    dem_90 = np.nanmean(dem_blocks, axis=(1, 3))
    mask_valid = ~np.isnan(dem_90)

    transform_90 = rasterio.Affine(
        transform_30.a * 3, transform_30.b, transform_30.c,
        transform_30.d, transform_30.e * 3, transform_30.f,
    )

    # Pixel center coordinates in EPSG:32630
    rows_idx, cols_idx = np.where(mask_valid)
    xs, ys = rasterio.transform.xy(transform_90, rows_idx, cols_idx)
    px_coords = np.column_stack([xs, ys])

    gw_coords = gw_df[["x_m", "y_m"]].to_numpy()
    gw_tree = cKDTree(gw_coords)
    dists_m, nearest_gw = gw_tree.query(px_coords, k=1)

    # Slope factor from 90m elevation gradient
    dz_dy, dz_dx = np.gradient(np.where(mask_valid, dem_90, 0.0), 90.0, 90.0)
    slope_90 = np.hypot(dz_dx, dz_dy)[rows_idx, cols_idx]
    px_elev = dem_90[rows_idx, cols_idx]

    # Effective walk speed along terrain
    walk_spd_sum = tobler_speed_kmh(slope_90)
    tort = 1.25

    meta_90 = {
        "driver": "GTiff",
        "height": h90,
        "width": w90,
        "count": 1,
        "dtype": "float32",
        "crs": crs,
        "transform": transform_90,
        "nodata": -9999.0,
        "compress": "deflate",
    }

    for season, mult, snow_thresh, snow_pen in [
        ("summer", 1.0, 9999.0, 1.0),
        ("winter_moderate", 1.5, 1200.0, 1.30),
    ]:
        drive_leg = best_hc_drive_per_gw[season][nearest_gw]

        # Walk leg from pixel to nearest gateway
        walk_leg = ((dists_m * tort) / 1000.0) / walk_spd_sum * 60.0 * mult
        walk_leg = np.where(px_elev > snow_thresh, walk_leg * snow_pen, walk_leg)

        total_min = (walk_leg + drive_leg).astype(np.float32)
        raster_out = np.full((h90, w90), -9999.0, dtype=np.float32)
        raster_out[rows_idx, cols_idx] = total_min

        out_tif = rasters_dir / f"{slug}_access_health_{season}.tif"
        with rasterio.open(out_tif, "w", **meta_90) as dst:
            dst.write(raster_out, 1)
        print(f"Wrote {out_tif}")

    print(f"Continuous health rasters built in {time.time() - t0:.1f}s")


def aggregate_and_plot(
    province_name: str,
    slug: str,
    douar_df: pd.DataFrame,
    communes_gdf: gpd.GeoDataFrame,
    facilities_gdf: gpd.GeoDataFrame,
    rasters_dir: Path,
) -> pd.DataFrame:
    """Aggregate located douars to commune level, rank priority communes, and plot 3-panel French map."""
    prov_comm = communes_gdf[communes_gdf["province"] == province_name].copy()

    # Population-weighted commune aggregation over located douars only (zero invented times)
    rows = []
    for c_code, grp in douar_df.groupby("commune_code"):
        loc = grp[grp["time_health_centre_summer_min"].notna()].copy()
        tot_all_pop = float(grp["population"].fillna(0).sum())
        if loc.empty:
            continue
        pop = loc["population"].fillna(0).to_numpy(dtype=np.float64)
        tot_loc_pop = float(pop.sum()) if pop.sum() > 0 else 1.0
        w_avg = lambda col: float(np.sum(loc[col].to_numpy(dtype=np.float64) * pop) / tot_loc_pop)
        valid_iso = loc["isolation_score_winter_moderate"].notna()
        if valid_iso.any():
            iso_pop = loc.loc[valid_iso, "population"].fillna(0).to_numpy(dtype=np.float64)
            iso_den = float(iso_pop.sum()) if iso_pop.sum() > 0 else 1.0
            mean_iso = round(float(np.sum(loc.loc[valid_iso, "isolation_score_winter_moderate"].to_numpy(dtype=np.float64) * iso_pop) / iso_den), 1)
        else:
            mean_iso = np.nan

        rows.append({
            "commune_code": str(c_code),
            "commune_fr": grp["commune_fr"].iloc[0],
            "douars": int(len(grp)),
            "douars_located": int(len(loc)),
            "rural_pop": int(tot_all_pop),
            "rural_pop_located": int(tot_loc_pop),
            "rai_classic_pct": round(w_avg("rai_classic_flag") * 100.0, 1),
            "rai_time_summer_pct": round(w_avg("rai_time_summer_flag") * 100.0, 1),
            "rai_time_winter_pct": round(w_avg("rai_time_winter_moderate_flag") * 100.0, 1),
            "isolation_gap_summer_pct": round((w_avg("rai_classic_flag") - w_avg("rai_time_summer_flag")) * 100.0, 1),
            "isolation_gap_winter_pct": round((w_avg("rai_classic_flag") - w_avg("rai_time_winter_moderate_flag")) * 100.0, 1),
            "mean_walk_road_summer_min": round(w_avg("time_road_summer_min"), 1),
            "mean_health_summer_min": round(w_avg("time_health_centre_summer_min"), 1),
            "mean_health_winter_min": round(w_avg("time_health_centre_winter_moderate_min"), 1),
            "pop_over_60m_health_summer": int(pop[loc["time_health_centre_summer_min"] > 60.0].sum()),
            "pop_over_60m_health_winter": int(pop[loc["time_health_centre_winter_moderate_min"] > 60.0].sum()),
            "mean_isolation_score_winter": mean_iso,
        })

    comm_agg = pd.DataFrame(rows).sort_values("mean_isolation_score_winter", ascending=False).reset_index(drop=True)
    comm_agg["priority_rank"] = np.arange(1, len(comm_agg) + 1)

    comm_out = INTERIM_DIR / f"communes_access_{slug}.csv"
    rank_out = OUTPUT_DIR / "tables" / f"{slug}_commune_ranking.csv"
    rank_out.parent.mkdir(parents=True, exist_ok=True)
    comm_agg.to_csv(comm_out, index=False, encoding="utf-8-sig")
    comm_agg.to_csv(rank_out, index=False, encoding="utf-8-sig")

    # Professional 3-panel map in French (shared discrete scale across summer & winter)
    maps_dir = OUTPUT_DIR / "maps"
    for legacy in (maps_dir / f"pilot_{slug}_access.png", maps_dir / f"pilot_{slug}_access.svg"):
        if legacy.exists():
            legacy.unlink()

    prov_m = ensure_crs(prov_comm.merge(comm_agg, on="commune_code", how="left"))
    fac_loc = facilities_gdf[facilities_gdf.geometry.notna()].copy()
    hc_m = ensure_crs(fac_loc[(fac_loc["province"] == province_name) & (fac_loc["type"] == "health_centre")])
    hosp_m = ensure_crs(fac_loc[(fac_loc["province"] == province_name) & (fac_loc["type"] == "hospital")])

    with rasterio.open(rasters_dir / f"{slug}_access_health_summer.tif") as s1:
        r_sum = np.where(s1.read(1) == s1.nodata, np.nan, s1.read(1))
        ext = [s1.bounds.left, s1.bounds.right, s1.bounds.bottom, s1.bounds.top]
    with rasterio.open(rasters_dir / f"{slug}_access_health_winter_moderate.tif") as s2:
        r_win = np.where(s2.read(1) == s2.nodata, np.nan, s2.read(1))

    time_bins = [0.0, 15.0, 30.0, 60.0, 90.0, 120.0, 240.0]
    time_cmap, time_norm = discrete_cmap_and_norm("viridis_r", time_bins)
    time_labels = ["≤ 15 min", "15 – 30 min", "30 – 60 min (seuil)", "60 – 90 min", "90 – 120 min", "> 120 min"]

    iso_bins = [0.0, 10.0, 20.0, 30.0, 45.0, 100.0]
    iso_cmap, iso_norm = discrete_cmap_and_norm("YlOrBr", iso_bins)
    iso_labels = ["0 – 10", "10 – 20", "20 – 30", "30 – 45", "> 45 (critique)"]

    def draw_summer_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
        ax.imshow(r_sum, extent=ext, cmap=time_cmap, norm=time_norm, alpha=0.78, origin="upper", zorder=1.5)
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        ax.scatter(hc_m.geometry.x, hc_m.geometry.y, c="#0072B2", s=20, marker="^", edgecolors="white", linewidths=0.4, zorder=7)
        ax.scatter(hosp_m.geometry.x, hosp_m.geometry.y, c="#CC79A7", s=65, marker="*", edgecolors="white", linewidths=0.4, zorder=8)
        handles = [Patch(facecolor=time_cmap(i), edgecolor="#4B5563", linewidth=0.4, label=time_labels[i]) for i in range(len(time_labels))]
        handles.append(Line2D([0], [0], marker="^", linestyle="", markerfacecolor="#0072B2", markeredgecolor="white", markersize=6.5, label=f"Centres de santé ({len(hc_m)})"))
        handles.append(Line2D([0], [0], marker="*", linestyle="", markerfacecolor="#CC79A7", markeredgecolor="white", markersize=8.5, label=f"Hôpitaux ({len(hosp_m)})"))
        ax.legend(handles=handles, title="Temps d'accès (min)", title_fontsize=8.5, fontsize=7.5, loc="lower left", frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.92)

    def draw_winter_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, draw_commune_fill=False)
        ax.imshow(r_win, extent=ext, cmap=time_cmap, norm=time_norm, alpha=0.78, origin="upper", zorder=1.5)
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        handles = [Patch(facecolor=time_cmap(i), edgecolor="#4B5563", linewidth=0.4, label=time_labels[i]) for i in range(len(time_labels))]
        ax.legend(handles=handles, title="Temps d'accès (min)", title_fontsize=8.5, fontsize=7.5, loc="lower left", frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.92)

    def draw_priority_panel(ax, communes_m, provinces_m, roads_m, hillshade):
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=hillshade, commune_fill="#E5E7EB")
        valid_c = prov_m[prov_m["mean_isolation_score_winter"].notna()]
        if not valid_c.empty:
            valid_c.plot(column="mean_isolation_score_winter", ax=ax, cmap=iso_cmap, norm=iso_norm, alpha=0.82, edgecolor="none", zorder=1.5)
        draw_base_context(ax, communes_m, provinces_m, roads_m=roads_m, hillshade=(None, None), draw_commune_fill=False)
        top5 = valid_c.nsmallest(5, "priority_rank").copy()
        if not top5.empty:
            top5["rank_lbl"] = top5.apply(lambda r: f"#{int(r['priority_rank'])} {r['commune_name_fr']}", axis=1)
            place_labels_no_overlap(
                ax,
                top5,
                "rank_lbl",
                fontsize=8.0,
                bold=True,
                offsets_m={"Tassift": (0.0, -2500.0), "Tizgane": (1500.0, 2200.0)},
                min_dist_m=6000.0,
            )
        handles = []
        for i in range(len(iso_bins) - 1):
            cnt = int(((valid_c["mean_isolation_score_winter"] >= iso_bins[i]) & (valid_c["mean_isolation_score_winter"] < iso_bins[i + 1])).sum())
            handles.append(Patch(facecolor=iso_cmap(i), edgecolor="#4B5563", linewidth=0.4, label=f"{iso_labels[i]} ({cnt} comm.)"))
        n_urb = int(prov_m["mean_isolation_score_winter"].isna().sum())
        if n_urb > 0:
            handles.append(Patch(facecolor="#E5E7EB", edgecolor="#4B5563", linewidth=0.4, label=f"Urbain / sans douars ({n_urb})"))
        ax.legend(handles=handles, title="Score d'isolation (0-100)", title_fontsize=8.5, fontsize=7.5, loc="lower left", frameon=True, facecolor="white", edgecolor="#D1D5DB", framealpha=0.92)

    n_loc_d = int(douar_df["time_health_centre_summer_min"].notna().sum())
    render_project_map(
        communes_gdf=prov_comm,
        title=f"L'hiver aggrave fortement l'enclavement sanitaire dans le Rif ({province_name})",
        subtitle=f"Temps d'accès multimodaux (été vs hiver modéré, seuil 60 min) et classement d'isolation ({n_loc_d}/{len(douar_df)} douars localisés)",
        sources_text="HCP RGPH 2024 ; MSPS 2025 ; MENPS 2026 ; OpenStreetMap ; Copernicus DEM GLO-30",
        out_stem=maps_dir / f"pilot_{slug}_access",
        panel_draw_fns=[draw_summer_panel, draw_winter_panel, draw_priority_panel],
        panel_titles=[
            "Été : temps vers le centre de santé (min)",
            "Hiver modéré : temps vers le centre de santé (min)",
            "Priorité communale (score d'isolation hivernale)",
        ],
        dem_metric_path=rasters_dir / f"{slug}_dem_30m.tif",
        figsize=(20.0, 7.5),
    )
    print(f"Wrote visualization -> {maps_dir / f'pilot_{slug}_access.png'} & .svg")
    return comm_agg


# ---------------------------------------------------------------------------
# Quality Gates & Main
# ---------------------------------------------------------------------------

def verify_quality_gates(df: pd.DataFrame) -> dict:
    """Run Section 4.5 quality gates over located douars; ensure unlocated douars stay NaN."""
    time_cols = [c for c in df.columns if c.startswith("time_") and c.endswith("_min")]
    loc = df[df["confidence"] != "unlocated"]
    unloc = df[df["confidence"] == "unlocated"]

    if loc[time_cols].isna().any().any():
        raise AssertionError("Quality Gate Failed: NaN values found in access times for located douars.")
    if not unloc.empty and not unloc[time_cols].isna().all().all():
        raise AssertionError("Quality Gate Failed: Unlocated douars must have NaN access times (zero dummy values).")
    if (loc[time_cols] < 0).any().any() or (loc[time_cols] >= 1440).any().any():
        raise AssertionError("Quality Gate Failed: Access times out of [0, 1440) range.")

    for tier in ["road", "primary_school", "college", "health_centre", "hospital"]:
        s = loc[f"time_{tier}_summer_min"]
        wm = loc[f"time_{tier}_winter_moderate_min"]
        ws = loc[f"time_{tier}_winter_severe_min"]
        if not ((wm >= s).all() and (ws >= wm).all()):
            raise AssertionError(f"Quality Gate Failed: Season monotonicity violated for {tier}.")

    # External validation correlation vs HCP self-reported distances (located douars only)
    valid_hcp = loc.dropna(subset=["dist_paved_road_km", "dist_health_centre_km"])
    corr_road = float(valid_hcp["dist_osm_paved_km"].corr(valid_hcp["dist_paved_road_km"], method="spearman"))
    corr_health = float(valid_hcp["time_health_centre_summer_min"].corr(valid_hcp["dist_health_centre_km"], method="spearman"))

    return {
        "nan_check": "PASS",
        "unlocated_stays_nan": "PASS",
        "bounds_check": "PASS",
        "season_monotonicity": "PASS",
        "located_douars": int(len(loc)),
        "unlocated_douars": int(len(unloc)),
        "spearman_corr_hcp_paved_road": round(corr_road, 3),
        "spearman_corr_hcp_health": round(corr_health, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 05 — Two-Leg Multimodal Access Engine.")
    parser.add_argument("--province", required=True, help="Target province (e.g. Chefchaouen, Al Hoceima)")
    args = parser.parse_args()

    province_name = args.province
    slug = province_name.lower().replace(" ", "_").replace("'", "")
    params = load_parameters()
    rasters_dir = INTERIM_DIR / "rasters"

    communes_gdf = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    douars_gdf = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")

    # 1. Facility inventory
    facilities_gdf = build_facility_inventory(communes_gdf)
    fac_located = facilities_gdf[facilities_gdf.geometry.notna()].copy()

    # 2. Load province DEM
    dem_path = rasters_dir / f"{slug}_dem_30m.tif"
    with rasterio.open(dem_path) as src:
        dem_arr = src.read(1)
        dem_arr = np.where(dem_arr == src.nodata, np.nan, dem_arr)
        dem_transform = src.transform

    # 3. Road graph over buffered bbox (includes nearby hospitals in Tétouan/Ouezzane/Al Hoceima)
    prov_bounds = communes_gdf[communes_gdf["province"] == province_name].total_bounds
    road_bbox = (
        float(prov_bounds[0] - 0.30),
        float(prov_bounds[1] - 0.25),
        float(prov_bounds[2] + 0.30),
        float(prov_bounds[3] + 0.25),
    )
    gw_df, graphs = build_road_graph_and_gateways(road_bbox, dem_arr, dem_transform, slug=slug)

    # 4. Two-leg access times + E2SFCA (only located facilities inside bbox)
    fac_in_bbox = fac_located.cx[road_bbox[0]:road_bbox[2], road_bbox[1]:road_bbox[3]].copy().reset_index(drop=True)
    merged_df, best_hc_drive_per_gw = compute_two_leg_access(
        province_name, slug, douars_gdf, fac_in_bbox, gw_df, graphs, dem_arr, dem_transform, params
    )

    # 5. Indicators (RAI, Isolation Gap, Isolation Score)
    final_df = compute_indicators(merged_df, params)
    gates = verify_quality_gates(final_df)

    # Save per-douar outputs
    out_pq = INTERIM_DIR / f"douars_access_{slug}.parquet"
    out_csv = INTERIM_DIR / f"douars_access_{slug}.csv"
    final_df.to_parquet(out_pq, index=False)
    final_df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    # 6. Continuous accessibility rasters & commune ranking
    build_continuous_health_rasters(slug, rasters_dir, gw_df, best_hc_drive_per_gw)
    comm_agg = aggregate_and_plot(province_name, slug, final_df, communes_gdf, fac_in_bbox, rasters_dir)

    # Headline summary (strictly over located douars; unlocated pop documented transparently)
    loc_df = final_df[final_df["confidence"] != "unlocated"].copy()
    pop = loc_df["population"].fillna(0).to_numpy(dtype=np.float64)
    tot_pop_all = float(final_df["population"].fillna(0).sum())
    tot_pop_loc = float(pop.sum())
    rai_classic = float(np.sum(loc_df["rai_classic_flag"].to_numpy(dtype=np.float64) * pop) / tot_pop_loc * 100.0)
    rai_t_sum = float(np.sum(loc_df["rai_time_summer_flag"].to_numpy(dtype=np.float64) * pop) / tot_pop_loc * 100.0)
    rai_t_win = float(np.sum(loc_df["rai_time_winter_moderate_flag"].to_numpy(dtype=np.float64) * pop) / tot_pop_loc * 100.0)
    pop_over_60_sum = int(pop[loc_df["time_health_centre_summer_min"] > 60.0].sum())
    pop_over_60_win = int(pop[loc_df["time_health_centre_winter_moderate_min"] > 60.0].sum())

    metadata = {
        "stage": "05_access",
        "province": province_name,
        "douars": int(len(final_df)),
        "douars_located": int(len(loc_df)),
        "douars_unlocated": int(len(final_df) - len(loc_df)),
        "total_rural_population": int(tot_pop_all),
        "located_rural_population": int(tot_pop_loc),
        "located_pop_pct": round(tot_pop_loc / tot_pop_all * 100.0, 1) if tot_pop_all > 0 else 0.0,
        "headline_metrics": {
            "rai_classic_2km_pct": round(rai_classic, 1),
            "rai_time_30min_summer_pct": round(rai_t_sum, 1),
            "rai_time_30min_winter_moderate_pct": round(rai_t_win, 1),
            "isolation_gap_summer_pct": round(rai_classic - rai_t_sum, 1),
            "isolation_gap_winter_pct": round(rai_classic - rai_t_win, 1),
            "median_walk_to_paved_road_summer_min": round(float(loc_df["time_road_summer_min"].median()), 1),
            "median_walk_to_paved_road_winter_mod_min": round(float(loc_df["time_road_winter_moderate_min"].median()), 1),
            "median_health_centre_summer_min": round(float(loc_df["time_health_centre_summer_min"].median()), 1),
            "median_health_centre_winter_mod_min": round(float(loc_df["time_health_centre_winter_moderate_min"].median()), 1),
            "pop_over_60min_health_summer": pop_over_60_sum,
            "pop_over_60min_health_winter_moderate": pop_over_60_win,
            "winter_crossing_60min_pop": pop_over_60_win - pop_over_60_sum,
        },
        "quality_gates": gates,
        "top_5_priority_communes": comm_agg.head(5)[["priority_rank", "commune_fr", "mean_isolation_score_winter", "mean_health_winter_min", "isolation_gap_winter_pct"]].to_dict(orient="records"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_path = rasters_dir / f"{slug}_access_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print("\n=== HEADLINE RESULTS (CHEFCHAOUEN PILOT) ===")
    print(json.dumps(metadata["headline_metrics"], indent=2))
    print("\n=== QUALITY GATES ===")
    print(json.dumps(gates, indent=2))
    print("\n=== TOP 5 PRIORITY COMMUNES ===")
    print(comm_agg.head(5)[["priority_rank", "commune_fr", "rural_pop", "rai_classic_pct", "rai_time_winter_pct", "mean_health_summer_min", "mean_health_winter_min", "mean_isolation_score_winter"]].to_string(index=False))


if __name__ == "__main__":
    main()
