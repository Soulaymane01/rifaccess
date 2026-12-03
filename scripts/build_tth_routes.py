#!/usr/bin/env python3
"""Build drawable « Trajet réel » routes for every located TTH douar.

For each of the 8 provinces, reuse the Stage 05 two-leg engine (anisotropic
Tobler walk to the k nearest road gateways + the province road graph) and the
same destination sets as the access pipeline:

* health centre: facilities_tth.parquet, type health_centre
* hospital: facilities_tth.parquet, type hospital (deduplicated by location)
* primary school: the official MENPS primary schools of the province plus
  outside-province OSM primary schools in the road bbox (same rule as 05c)

Output: dashboard/data/routes/<province-slug>/<kind>.json
Each file has the same shape as the old Chefchaouen route files:
  { "_about": ..., "douars": { code: { "geoms": [...], "seasons": {...} } } }

Run from the repository root:
    .venv/bin/python scripts/build_tth_routes.py
    .venv/bin/python scripts/build_tth_routes.py --province "Al Hoceima"
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.sparse import coo_matrix, hstack, vstack, csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from rifaccess.config import INTERIM_DIR, load_parameters  # noqa: E402
from rifaccess.geo import metric_crs  # noqa: E402
from rifaccess.scaling import TTH_PROVINCES, province_slug  # noqa: E402

OUT = ROOT / "dashboard" / "data" / "routes"
SEASONS = (("summer", "summer", 1.0), ("winter", "winter_moderate", 1.5), ("severe", "winter_severe", 2.2))
KINDS = ("health", "hospital", "school")


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "pipelines" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


access05 = load_module("access05", "05_access.py")
s05c = load_module("stage05c", "05c_constraints_and_official_schools.py")
params = load_parameters()
m_crs = metric_crs()
to_ll = Transformer.from_crs(m_crs, "EPSG:4326", always_xy=True)


def ll(x: float, y: float) -> list[float]:
    lon, lat = to_ll.transform(x, y)
    return [round(lon, 5), round(lat, 5)]


def line_ll(xy: np.ndarray, tol: float = 18.0) -> list[list[float]]:
    if len(xy) < 2:
        return [ll(*xy[0])] * 2
    simp = np.asarray(LineString(xy).simplify(tol, preserve_topology=False).coords)
    lon, lat = to_ll.transform(simp[:, 0], simp[:, 1])
    return [[round(a, 5), round(b, 5)] for a, b in zip(lon, lat)]


def destinations_for(kind: str, province: str, slug: str, fac: gpd.GeoDataFrame, communes: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if kind == "health":
        dest = fac[fac["type"] == "health_centre"][["name", "geometry"]].to_crs(m_crs).reset_index(drop=True)
    elif kind == "hospital":
        dest = fac[fac["type"] == "hospital"][["name", "geometry"]].to_crs(m_crs).reset_index(drop=True)
        dest["_key"] = dest.geometry.apply(lambda g: (round(g.x, 1), round(g.y, 1)))
        dest = dest.drop_duplicates("_key").drop(columns="_key").reset_index(drop=True)
    elif kind == "school":
        bbox = s05c.school_road_bbox(communes, province)
        ps_bbox = fac.cx[bbox[0]:bbox[2], bbox[1]:bbox[3]]
        ps_bbox = ps_bbox[ps_bbox["type"] == "primary_school"]
        official = pd.read_csv(INTERIM_DIR / f"primary_schools_official_{slug}.csv")
        loc = official[official["lat"].notna() & official["lon"].notna()]
        off = gpd.GeoDataFrame(
            loc[["name"]].copy(),
            geometry=gpd.points_from_xy(loc["lon"], loc["lat"]),
            crs="EPSG:4326",
        )
        outside = ps_bbox[ps_bbox["province"] != province][["name", "geometry"]]
        dest = gpd.GeoDataFrame(
            pd.concat([off, outside.to_crs("EPSG:4326")], ignore_index=True),
            geometry="geometry", crs="EPSG:4326",
        ).to_crs(m_crs).reset_index(drop=True)
    else:
        raise ValueError(kind)
    dest = dest[dest.geometry.notna() & ~dest.geometry.is_empty].reset_index(drop=True)
    return dest


def routes_to(engine, gw_xy: np.ndarray, n_gw: int, dest: gpd.GeoDataFrame, douars_m: gpd.GeoDataFrame) -> dict[str, list[dict]]:
    xy = np.column_stack([dest.geometry.x.to_numpy(), dest.geometry.y.to_numpy()])
    snap_d, snap_g = engine.tree.query(xy, k=1)
    snap_base = (snap_d / 1000.0) / 4.5 * 60.0
    names = dest["name"].fillna("").astype(str).to_numpy()
    out: dict[str, list[dict]] = {}
    for key, s, mult in SEASONS:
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
            res.append({
                "t": t_two,
                "walk": walk1 + snap_c,
                "drive": float(dist[g]) - snap_c,
                "f": int(f),
                "geom": {
                    "w1": [ll(dx, dy), ll(*gw_xy[g])],
                    "d": line_ll(gw_xy[nodes]),
                    "w2": [ll(*gw_xy[gl]), ll(*xy[f])],
                },
            })
        out[key] = res
        print(f"    {key}: done", flush=True)
    out["_names"] = names  # type: ignore[assignment]
    out["_xy"] = xy  # type: ignore[assignment]
    return out


def gate(kind: str, res: dict, ref: pd.DataFrame, douars_m: gpd.GeoDataFrame) -> None:
    if kind == "school":
        col = "time_primary_school_{}_min"
    elif kind == "health":
        col = "time_health_centre_{}_min"
    else:
        col = "time_hospital_{}_min"
    ref = ref.set_index("douar_code")
    for key, s, _ in SEASONS:
        r = ref.reindex(douars_m["douar_code"])[col.format(s)].to_numpy(dtype=float)
        t = np.array([x["t"] for x in res[key]])
        ok = np.isfinite(r)
        diff = np.abs(np.maximum(t, 0) - r)[ok]
        print(f"    gate {kind} {key}: median |diff| {np.median(diff):.3f} min, p95 {np.percentile(diff, 95):.2f}, max {diff.max():.2f}", flush=True)


def pack(res: dict, i: int, douar_code: str) -> dict:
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--province", default=None, help="Province name (default: all 8 TTH provinces)")
    ap.add_argument("--kinds", default="health,hospital,school", help="Comma-separated subset of health,hospital,school")
    args = ap.parse_args()
    provinces = TTH_PROVINCES if not args.province else [args.province]
    kinds = tuple(k.strip() for k in args.kinds.split(",") if k.strip())
    for p in provinces:
        if p not in TTH_PROVINCES:
            raise SystemExit(f"Unknown province {p!r}; expected one of {TTH_PROVINCES}")

    douars = gpd.read_parquet(INTERIM_DIR / "douars_geolocated.parquet")
    douars["douar_code"] = douars["douar_code"].astype(str)
    fac_all = gpd.read_parquet(INTERIM_DIR / "facilities_tth.parquet")
    fac_all = fac_all[fac_all.geometry.notna() & ~fac_all.geometry.is_empty].copy()
    communes = gpd.read_file(INTERIM_DIR / "osm" / "tth_communes.gpkg")
    if communes.crs is None or communes.crs.to_epsg() != 4326:
        communes = communes.to_crs("EPSG:4326")

    for province in provinces:
        slug = province_slug(province)
        print(f"\n=== {province} ({slug}) ===", flush=True)
        d = douars[douars["province_fr"] == province].copy()
        d = d[d.geometry.notna() & ~d.geometry.is_empty].to_crs(m_crs).reset_index(drop=True)
        if d.empty:
            print("  no located douars; skipped")
            continue
        engine = s05c.TwoLegEngine(d, access05, params, slug)
        gw = pd.read_parquet(INTERIM_DIR / f"{slug}_gateways.parquet")
        gw_xy = gw[["x_m", "y_m"]].to_numpy()
        n_gw = len(gw_xy)
        ref = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}.parquet").assign(douar_code=lambda x: x["douar_code"].astype(str))
        ref_school = pd.read_parquet(INTERIM_DIR / f"douars_access_{slug}_official_schools.parquet").assign(douar_code=lambda x: x["douar_code"].astype(str))
        out_dir = OUT / slug
        out_dir.mkdir(parents=True, exist_ok=True)

        for kind in kinds:
            dest = destinations_for(kind, province, slug, fac_all, communes)
            print(f"  {kind}: {len(dest)} destinations, {len(d)} located douars", flush=True)
            res = routes_to(engine, gw_xy, n_gw, dest, d)
            gate(kind, res, ref_school if kind == "school" else ref, d)
            doc = {
                "_about": (
                    f"Itinéraires douar -> {kind} pour la province de {province}, reconstruits avec le moteur à deux étapes "
                    "de l'équipe (marche Tobler anisotrope + réseau routier OSM, Dijkstra). "
                    "w1 = marche jusqu'à la route, d = trajet en véhicule, w2 = marche de la route à l'équipement."
                ),
                "province": province,
                "kind": kind,
                "douars": {
                    code: pack(res, i, code)
                    for i, code in enumerate(d["douar_code"])
                },
            }
            path = out_dir / f"{kind}.json"
            path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.2f} MB)", flush=True)


if __name__ == "__main__":
    main()
