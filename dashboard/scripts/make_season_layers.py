"""Rebuilds the season layers of the dashboard from the team's current files (run from the repository root).

    python dashboard/scripts/make_season_layers.py

Inputs (team):
  output/handoff/r1_villages.csv                                  contract: population, winter times (Soulaymane)
  data/interim/douars_access_chefchaouen.parquet                  Stage 05 summer / winter / heavy-snow times (Mohamed)
  data/interim/douars_access_chefchaouen_official_schools.parquet Stage 05c times to the 151 official schools (Mohamed)
Outputs (read by src/lib/data.ts and TopBar):
  dashboard/data/season_times.csv   summer and heavy-snow times per service
  dashboard/data/health_legs.csv    walk and drive legs to the health centre (summer, winter)
  dashboard/data/health_severe.csv  heavy-snow time to the health centre and the hospital
  dashboard/data/severe_summary.json population beyond 60 min (health centre) per season, beyond 120 min (hospital)

A season value is kept only where the Stage 05 winter time equals the contract's winter time (|diff| < 0.05 min),
so the three seasons of a douar always come from the same computation.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
INTERIM = ROOT / "data" / "interim"
OUT = ROOT / "dashboard" / "data"
TOL = 0.05

v = pd.read_csv(ROOT / "output" / "handoff" / "r1_villages.csv", dtype={"douar_code": str, "commune_code": str})
acc = pd.read_parquet(INTERIM / "douars_access_chefchaouen.parquet")
acc["douar_code"] = acc["douar_code"].astype(str)
sch = pd.read_parquet(INTERIM / "douars_access_chefchaouen_official_schools.parquet")
sch["douar_code"] = sch["douar_code"].astype(str)
acc = acc.drop(columns=[c for c in acc.columns if c.startswith("time_primary_school_")]).merge(
    sch[["douar_code", "time_primary_school_summer_min", "time_primary_school_winter_moderate_min", "time_primary_school_winter_severe_min"]],
    on="douar_code", how="left")
# Keep only the Stage 05 time / leg columns (the access table also carries population, names...).
acc = acc[["douar_code"] + [c for c in acc.columns if c.startswith(("time_", "leg1_", "leg2_"))]]
d = v[["douar_code", "commune_name_fr", "population", "time_health_winter_min", "time_health_summer_min", "time_hospital_winter_min",
       "time_primary_school_winter_min", "time_college_winter_min", "time_road_winter_min"]].merge(acc, on="douar_code", how="left")

services = {"health": "health_centre", "hospital": "hospital", "school": "primary_school", "college": "college", "road": "road"}
contract = {"health": "time_health_winter_min", "hospital": "time_hospital_winter_min", "school": "time_primary_school_winter_min",
            "college": "time_college_winter_min", "road": "time_road_winter_min"}
st = pd.DataFrame({"douar_code": d["douar_code"]})
kept = {}
for k, tier in services.items():
    ok = (d[f"time_{tier}_winter_moderate_min"] - d[contract[k]]).abs() < TOL
    kept[k] = int(ok.sum())
    for s, col in (("summer", "summer"), ("severe", "winter_severe")):
        st[f"{k}_{s}_min"] = np.where(ok, d[f"time_{tier}_{col}_min"].round(2), np.nan)
st = st.drop(columns=["health_summer_min"])  # health summer comes from the contract itself
st.to_csv(OUT / "season_times.csv", index=False)

ok_h = (d["time_health_centre_winter_moderate_min"] - d["time_health_winter_min"]).abs() < TOL
legs = pd.DataFrame({
    "douar_code": d["douar_code"],
    "walk_winter_min": d["leg1_walk_health_winter_moderate_min"].round(1), "drive_winter_min": d["leg2_drive_health_winter_moderate_min"].round(1),
    "walk_summer_min": d["leg1_walk_health_summer_min"].round(1), "drive_summer_min": d["leg2_drive_health_summer_min"].round(1),
})[ok_h]
legs.to_csv(OUT / "health_legs.csv", index=False)
pd.DataFrame({"douar_code": d["douar_code"], "time_health_severe_min": st["health_severe_min"],
              "time_hospital_severe_min": st["hospital_severe_min"]}).dropna().to_csv(OUT / "health_severe.csv", index=False)

pop = d["population"].fillna(0)
sev_h = st["health_severe_min"]
summary = {
    "source": "output/handoff/r1_villages.csv (contrat) + data/interim/douars_access_chefchaouen.parquet (étape 05, Mohamed), colonnes *_winter_severe_min",
    "pop_total": int(pop.sum()),
    "pop_beyond_60": {
        "summer": int(pop[d["time_health_summer_min"] > 60].sum()),
        "winter": int(pop[d["time_health_winter_min"] > 60].sum()),
        "severe": int(pop[sev_h > 60].sum()),
    },
    "hospital_beyond_120": {
        "winter": int(pop[d["time_hospital_winter_min"] > 120].sum()),
        "severe": int(pop[st["hospital_severe_min"] > 120].sum()),
    },
}
extra = d.assign(p=pop)[(sev_h > 60) & ~(d["time_health_winter_min"] > 60)].groupby("commune_name_fr")["p"].sum().sort_values(ascending=False)
summary["top_communes_extra"] = [[c, int(p)] for c, p in extra.head(5).items()]
(OUT / "severe_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("season_times.csv kept per service:", kept)
print(f"health_legs.csv: {len(legs)} douars")
print("severe_summary.json:", json.dumps(summary["pop_beyond_60"]), "hospital >120:", json.dumps(summary["hospital_beyond_120"]))
