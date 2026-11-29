"""Rebuilds the equipment layer of the map from the team's current files (run from the repository root).

    python dashboard/scripts/make_facilities_layer.py

Inputs (team, Stage 05 / 05c — Mohamed):
  data/interim/facilities_tth.geojson                  fused TTH inventory, located facilities only (zero fallback)
  data/interim/primary_schools_official_chefchaouen.csv the 151 official MENPS primary schools of Chefchaouen
  data/interim/health_facility_capacity_chefchaouen.csv official MSPS category of each health facility
  data/interim/health_capacity_category_mapping.csv     category labels
Output:
  dashboard/data/facilities.geojson

Same destinations as the access engine: health centres, hospitals and colleges from facilities_tth; in Chefchaouen the
primary schools are the official list (the team's school times and the school EARI use it). Facilities without
coordinates are not drawn (the team never invents a position).
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INTERIM = ROOT / "data" / "interim"
OUT = ROOT / "dashboard" / "data" / "facilities.geojson"
CONF = {"high": 0.9, "medium": 0.7}

tth = json.loads((INTERIM / "facilities_tth.geojson").read_text(encoding="utf-8"))
with open(INTERIM / "health_facility_capacity_chefchaouen.csv", encoding="utf-8") as f:
    cap = {r["facility_id"]: r for r in csv.DictReader(f)}
with open(INTERIM / "health_capacity_category_mapping.csv", encoding="utf-8") as f:
    labels = {r["category"]: r["official_label"] for r in csv.DictReader(f)}
with open(INTERIM / "primary_schools_official_chefchaouen.csv", encoding="utf-8") as f:
    schools = list(csv.DictReader(f))

features = []
for ft in tth["features"]:
    p, g = ft["properties"], ft.get("geometry")
    if not g or not g.get("coordinates"):
        continue
    if p.get("type") == "primary_school" and p.get("province") == "Chefchaouen":
        continue  # replaced by the official list below
    props = {k: p.get(k) for k in ("facility_id", "name", "type", "commune_code", "province", "source", "confidence")}
    c = cap.get(p.get("facility_id"))
    if c and c.get("category"):
        props["category"] = c["category"]
        props["category_label"] = labels.get(c["category"], c["category"])
    features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(x, 6) for x in g["coordinates"][:2]]}, "properties": props})

located = 0
for s in schools:
    if not s.get("lat") or not s.get("lon"):
        continue
    located += 1
    features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(float(s["lon"]), 6), round(float(s["lat"]), 6)]},
                     "properties": {"facility_id": s["school_id"], "name": s["name"], "type": "primary_school", "commune_code": s["commune_code"],
                                    "province": "Chefchaouen", "source": "MENPS 2026 (liste officielle)", "confidence": CONF.get(s.get("confidence"), 0.5)}})

OUT.write_text(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
ch = Counter(f["properties"]["type"] for f in features if f["properties"].get("province") == "Chefchaouen")
print(f"facilities.geojson: {len(features)} located facilities; Chefchaouen: {dict(ch)} "
      f"(official schools located {located}/{len(schools)})")
