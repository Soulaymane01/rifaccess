"""Builds the « Trajet » routes of the douar card from the team's access engine (run from the repository root).

    python dashboard/scripts/make_routes.py

Output (read by src/lib/routes.ts, loaded only when a « Trajet » button is clicked):
  dashboard/data/routes.json   for every located pilot douar, the itinerary to
      - the nearest health centre (facilities_tth.parquet, type health_centre, same destinations as Stage 05),
      - the nearest official primary school (primary_schools_official_chefchaouen.csv + outside-province OSM
        primary schools in the road bbox, same destinations as Stage 05c),
    for summer, winter (moderate) and heavy snow (severe), each as
      walk leg 1 (douar -> road gateway), drive leg (road gateways), walk leg 2 (gateway -> equipment),
      or a single direct walk when the equipment is < 3 km and walking is faster (Stage 05 fallback).

No new routing model: the script reuses the team's Stage 05c TwoLegEngine (Mohamed's anisotropic Tobler walk to the
k=8 nearest gateways + Stage 05 road graph chefchaouen_road_edges.parquet) and only adds the predecessors of the
road Dijkstra so the path can be drawn. A validation gate compares the totals with the team's tables.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.sparse import coo_matrix, vstack, hstack, csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from rifaccess.config import INTERIM_DIR, load_parameters  # noqa: E402
from rifaccess.geo import metric_crs  # noqa: E402

OUT = ROOT / "dashboard" / "data" / "routes.json"
SEASONS = (("summer", "summer", 1.0), ("winter", "winter_moderate", 1.5), ("severe", "winter_severe", 2.2))


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "pipelines" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


access05 = load("access05", "05_access.py")
s05c = load("stage05c", "05c_constraints_and_official_schools.py")
params = load_parameters()
m_crs = metric_crs()
to_ll = Transformer.from_crs(m_crs, "EPSG:4326", always_xy=True)

douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
douars = douars[douars["province_fr"] == "Chefchaouen"].copy()
douars["douar_code"] = douars["douar_code"].astype(str)
douars_m = douars[douars.geometry.notna()].to_crs(m_crs).reset_index(drop=True)
print(f"{len(douars_m)} located pilot douars; building the Stage 05c two-leg engine (walk legs)...")
engine = s05c.TwoLegEngine(douars_m, access05, params)
gw = pd.read_parquet(INTERIM_DIR / "chefchaouen_gateways.parquet")
gw_xy = gw[["x_m", "y_m"]].to_numpy()
n_gw = len(gw_xy)

# ---- Destinations (same sets as the team) ----
fac = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
fac = fac[fac.geometry.notna() & ~fac.geometry.is_empty].copy()
health = fac[fac["type"] == "health_centre"][["name", "geometry"]].to_crs(m_crs).reset_index(drop=True)

communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
bbox = s05c.school_road_bbox(communes)
ps_bbox = fac.cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
ps_bbox = ps_bbox[ps_bbox["type"] == "primary_school"]
schools_df = pd.read_csv(INTERIM_DIR / "primary_schools_official_chefchaouen.csv")
loc = schools_df[schools_df["lat"].notna() & schools_df["lon"].notna()]
off = gpd.GeoDataFrame(loc[["name"]].copy(), geometry=gpd.points_from_xy(loc["lon"], loc["lat"]), crs="EPSG:4326")
outside = ps_bbox[ps_bbox["province"] != "Chefchaouen"][["name", "geometry"]]
school = gpd.GeoDataFrame(pd.concat([off, outside.to_crs("EPSG:4326")], ignore_index=True), geometry="geometry", crs="EPSG:4326")
school = school.to_crs(m_crs).reset_index(drop=True)


def ll(x: float, y: float) -> list[float]:
    lon, lat = to_ll.transform(x, y)
    return [round(lon, 5), round(lat, 5)]


def line_ll(xy: np.ndarray, tol: float = 12.0) -> list[list[float]]:
    if len(xy) < 2:
        return [ll(*xy[0])] * 2
    simp = np.asarray(LineString(xy).simplify(tol, preserve_topology=False).coords)
    lon, lat = to_ll.transform(simp[:, 0], simp[:, 1])
    return [[round(a, 5), round(b, 5)] for a, b in zip(lon, lat)]


def routes_to(dest: gpd.GeoDataFrame) -> dict[str, list[dict]]:
    """Per season and douar: the fastest two-leg (or direct-walk) itinerary to the nearest destination."""
    xy = np.column_stack([dest.geometry.x.to_numpy(), dest.geometry.y.to_numpy()])
    snap_d, snap_g = engine.tree.query(xy, k=1)
    snap_base = (snap_d / 1000.0) / 4.5 * 60.0
    names = dest["name"].fillna("").astype(str).to_numpy()
    out: dict[str, list[dict]] = {}
    for key, s, mult in SEASONS:
        # Multi-source Dijkstra: a virtual node linked to every destination gateway with its snap walk.
        best: dict[int, tuple[float, int]] = {}
        for f, g in enumerate(snap_g):
            c = float(snap_base[f] * mult) + 1e-9
            if c < best.get(int(g), (np.inf, -1))[0]:
                best[int(g)] = (c, f)
        cols = np.fromiter(best.keys(), dtype=np.int64)
        w = np.array([best[int(g)][0] for g in cols])
        G = engine.graphs[s].tocsr()
        top = hstack([G, csr_matrix((n_gw, 1))])
        bottom = coo_matrix((w, (np.zeros(len(cols), dtype=np.int64), cols)), shape=(1, n_gw + 1))
        big = vstack([top, bottom]).tocsr()
        dist, pred = dijkstra(big, directed=True, indices=n_gw, return_predecessors=True)
        res = []
        for i in range(len(douars_m)):
            dx, dy = engine.d_xy[i]
            gs = engine.g_carr[i]
            two = engine.walk[s][i] + dist[gs]
            j = int(np.argmin(two))
            t_two = float(two[j])
            # Stage 05 direct-walk fallback (< 3 km straight line)
            close = np.where(np.hypot(xy[:, 0] - dx, xy[:, 1] - dy) < 3000.0)[0]
            t_dir, f_dir = np.inf, -1
            for f in close:
                wv = access05.anisotropic_walk_minutes(dx, dy, xy[f, 0], xy[f, 1], engine.dem, engine.dem_t)
                t = float(wv[[k for k, _, _ in SEASONS].index(key)])
                if t < t_dir:
                    t_dir, f_dir = t, int(f)
            if t_dir < t_two:
                res.append({"t": t_dir, "walk": t_dir, "drive": 0.0, "f": f_dir,
                            "geom": {"w1": [ll(dx, dy), ll(*xy[f_dir])], "d": [], "w2": []}})
                continue
            g = int(gs[j])
            nodes = [g]
            while True:
                p = int(pred[nodes[-1]])
                if p == n_gw or p < 0:
                    break
                nodes.append(p)
            gl = nodes[-1]
            snap_c, f = best[gl]
            walk1 = float(engine.walk[s][i][j])
            res.append({"t": t_two, "walk": walk1 + snap_c, "drive": float(dist[g]) - snap_c, "f": int(f),
                        "geom": {"w1": [ll(dx, dy), ll(*gw_xy[g])], "d": line_ll(gw_xy[nodes]), "w2": [ll(*gw_xy[gl]), ll(*xy[f])]}})
        out[key] = res
        print(f"  {key}: done")
    out["_names"] = names  # type: ignore[assignment]
    out["_xy"] = xy  # type: ignore[assignment]
    return out


def gate(label: str, res: dict, ref: pd.DataFrame, col: str) -> None:
    ref = ref.set_index("douar_code")
    for key, s, _ in SEASONS:
        r = ref.reindex(douars_m["douar_code"])[col.format(s)].to_numpy(dtype=float)
        t = np.array([x["t"] for x in res[key]])
        ok = np.isfinite(r)
        diff = np.abs(np.maximum(t, 0) - r)[ok]
        print(f"  gate {label} {key}: median |diff| {np.median(diff):.3f} min, p95 {np.percentile(diff, 95):.2f}, max {diff.max():.2f} (team values keep a seasonal monotonic guard)")


print("Health centre routes...")
h = routes_to(health)
gate("health", h, pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen.parquet").assign(douar_code=lambda d: d["douar_code"].astype(str)), "time_health_centre_{}_min")
print("Official primary school routes...")
sc = routes_to(school)
gate("school", sc, pd.read_parquet(INTERIM_DIR / "douars_access_chefchaouen_official_schools.parquet").assign(douar_code=lambda d: d["douar_code"].astype(str)), "time_primary_school_{}_min")


def pack(res: dict, i: int) -> dict:
    geoms: list[dict] = []
    seasons: dict[str, dict] = {}
    for key, _, _ in SEASONS:
        r = res[key][i]
        g = {**r["geom"], "dest": ll(*res["_xy"][r["f"]]), "name": str(res["_names"][r["f"]])}
        k = next((n for n, x in enumerate(geoms) if x == g), None)
        if k is None:
            geoms.append(g)
            k = len(geoms) - 1
        seasons[key] = {"g": k, "walk": round(r["walk"], 1), "drive": round(r["drive"], 1), "t": round(r["t"], 1)}
    return {"geoms": geoms, "seasons": seasons}


doc = {
    "_about": ("Itinéraires douar -> centre de santé / école primaire officielle, reconstruits avec le moteur à deux étapes de l'équipe "
               "(marche Tobler anisotrope vers les 8 passerelles les plus proches + réseau routier OSM de l'étape 05, Dijkstra). "
               "w1 = marche jusqu'à la route, d = trajet en véhicule, w2 = marche de la route à l'équipement. "
               "Construit par dashboard/scripts/make_routes.py."),
    "douars": {code: {"health": pack(h, i), "school": pack(sc, i)} for i, code in enumerate(douars_m["douar_code"])},
}
OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"routes.json: {len(doc['douars'])} douars, {OUT.stat().st_size / 1e6:.1f} MB")
