"""Builds the Investment Lab inputs from the team's files (run from the repository root).

    python dashboard/scripts/make_site_reach.py

Outputs (committed with the dashboard, read by src/lib/data.ts):
  dashboard/data/candidate_sites.csv  all 523 feasible sites (Stage 09, Soulaymane) with
      - the Stage 05c screening flags (Mohamed, candidate_sites_constraints_chefchaouen.csv),
      - eligible_for_r2: same policy as src/rifaccess/constraints.py and config/parameters.yml
        (exclude protected area and JRC 100-year flood zone),
      - near_existing_health: within 1 km of an existing health centre (same rule as pipelines/09_sites.py),
      - near_existing_school: from output/tables/school_sites_scored.csv (pipelines/14_school_siting.py),
      - health_candidate / school_candidate: the exact sets pipelines 11 and 14 give to the solver
        (456 health sites, 435 school sites in the 2026-11-27 data).
  dashboard/data/site_reach.json  for every candidate site, the douars it reaches within 120 min in winter,
      from the Stage 05b site x douar matrix (Mohamed, chefchaouen_site_douar_times.parquet).

The dashboard evaluates any set of sites with these files exactly as pipelines/11_optimize.py does:
every handoff plan (27 health, 27 school) is reproduced (people reached, vulnerable newly covered,
coverage %, mean time). The M2 suitability score is not exported (contract: never shown).
"""
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[2]
INTERIM = ROOT / "data" / "interim"
TABLES = ROOT / "output" / "tables"
HANDOFF = ROOT / "output" / "handoff"
OUT = ROOT / "dashboard" / "data"
MAX_MIN = 120
METRIC = "EPSG:32630"  # same CRS as pipelines/09_sites.py

m2 = pd.read_csv(TABLES / "m2_suitability_sites.csv", dtype={"commune_code": str})
school = pd.read_csv(TABLES / "school_sites_scored.csv", dtype={"commune_code": str})
cons = pd.read_csv(INTERIM / "candidate_sites_constraints_chefchaouen.csv", dtype={"commune_code": str})

# Distance to the nearest existing health centre of the province (pipelines/09_sites.py).
fac = gpd.read_parquet(INTERIM / "facilities_tth.parquet")
hc = fac[(fac["type"] == "health_centre") & fac["province"].astype(str).str.contains("Chefchaouen", case=False, na=False)].to_crs(METRIC)
hc = hc[hc.geometry.notna() & ~hc.geometry.is_empty]  # facilities_tth keeps unlocated facilities (no coordinates)
pts = gpd.GeoSeries(gpd.points_from_xy(m2["lon"], m2["lat"]), crs="EPSG:4326").to_crs(METRIC)
dist, _ = cKDTree(np.column_stack([hc.geometry.x, hc.geometry.y])).query(np.column_stack([pts.x, pts.y]), k=1)

df = m2[["site_id", "commune_code", "commune_name_fr", "lon", "lat", "elevation_m", "slope_pct", "dist_road_m", "dist_paved_road_m", "pop_5km", "pop_10km"]].copy()
df["dist_nearest_health_km"] = (dist / 1000.0).round(3)
df["near_existing_health"] = (dist / 1000.0 < 1.0).astype(int)
df = df.merge(school[["site_id", "dist_nearest_primary_school_km", "near_existing_school"]], on="site_id", how="left")
flags = ["in_protected_area_osm", "in_forest_osm", "dist_river_m", "near_river_100m", "flood_zone_100yr_jrc", "flood_zone_500yr_jrc"]
df = df.merge(cons[["site_id", *flags]], on="site_id", how="left")
df["eligible_for_r2"] = ((df["in_protected_area_osm"] == 0) & (df["flood_zone_100yr_jrc"] == 0)).astype(int)
df["constraint_status"] = np.where(df["in_protected_area_osm"] == 1, "excluded_protected_area",
                          np.where(df["flood_zone_100yr_jrc"] == 1, "excluded_flood_100yr",
                                   df["site_id"].map(school.set_index("site_id")["constraint_status"])))
df["health_candidate"] = ((df["eligible_for_r2"] == 1) & (df["near_existing_health"] == 0)).astype(int)
df["school_candidate"] = ((df["eligible_for_r2"] == 1) & (df["near_existing_school"] == 0)).astype(int)
for col, f in (("health_plans", "r2_sites.csv"), ("school_plans", "school_sites.csv")):
    n = pd.read_csv(HANDOFF / f).groupby("site_id")["plan_id"].nunique()
    df[col] = df["site_id"].map(n).fillna(0).astype(int)
df["lon"] = df["lon"].round(6); df["lat"] = df["lat"].round(6)
df.to_csv(OUT / "candidate_sites.csv", index=False)
print(f"candidates: health {int(df['health_candidate'].sum())}, school {int(df['school_candidate'].sum())} of {len(df)}")

keep = set(df.loc[(df["health_candidate"] == 1) | (df["school_candidate"] == 1), "site_id"])
m = pd.read_parquet(INTERIM / "chefchaouen_site_douar_times.parquet", columns=["site_id", "douar_code", "time_winter_min"])
m["site_id"] = m["site_id"].astype(str); m["douar_code"] = m["douar_code"].astype(str)
m = m[m["site_id"].isin(keep) & (m["time_winter_min"] <= MAX_MIN)]
douars = sorted(m["douar_code"].unique()); ix = {d: i for i, d in enumerate(douars)}
sites = {s: [] for s in sorted(keep)}
for s, g in m.groupby("site_id"):
    sites[s] = [x for d, t in zip(g["douar_code"], g["time_winter_min"]) for x in (ix[d], int(round(float(t) * 10)))]
doc = {"_about": ("Douars reached by each candidate site (health or school) within 120 min in winter, from the team's Stage 05b "
                  "site x douar matrix (time_winter_min). Compact: sites[id] = [douar index, minutes x 10, ...]; douars[index] = douar_code. "
                  "Built by dashboard/scripts/make_site_reach.py."),
       "max_min": MAX_MIN, "douars": douars, "sites": sites}
(OUT / "site_reach.json").write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
print(f"site_reach.json: {len(sites)} sites, {len(m)} site-douar pairs <= {MAX_MIN} min")
