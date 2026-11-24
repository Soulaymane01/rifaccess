# RifAccess — Four-Week Plan

> **Update 2026-11-24:** field visits and interviews are not possible. Field validation is replaced by desk validation. See `coding-plan.md` and `../desk-validation.md`. The schedule and the rest of the method stand.

**Goal:** a working **R1 + R2 + dashboard** that a planner can use, with a credible validation story.
**Non-goal:** the convoy (R3) is an optional add-on. It comes after the core is stable. A perfect national model and a production system are also out of scope.

**The sequence:**

```
Data → GIS access engine → M1 / R1 → M2 + OR / R2 → dashboard → validation → pitch
```

---

## Phase 0 — decisions (before Week 1)

Close these before downloading anything:

- **Pilot province.** Chefchaouen (decided).
- **Thresholds.** 30 min to a primary school, 60 min to a health centre, 90–120 min by road to a hospital, 30 min to an all-season road. Validate with the health and education directorates.
- **Capacity data.** Request staff/beds/classrooms from the Ministry; use type-based proxies in the meantime, with a sensitivity test.
- **Village geolocation.** OSM names + satellite building clusters + field checks. Every point gets a confidence level.
- **Roles.** Spatial/ML lead, ML/OR lead, backend/data lead, frontend lead, design/product lead; optional field validation.
- **Licenses.** OSM is ODbL; check HCP terms; Ookla is non-commercial.

**Definition of done:** one pilot province chosen, thresholds written down, data access confirmed, roles assigned.

---

## Week 1 — Data foundation and pilot

**Build**

- Download commune boundaries, the HCP douar table, OSM roads/facilities, Copernicus DEM, land cover, schools and clinics.
- Crosswalk the 6 ambiguous commune names.
- Geolocate the ~3,020 douars with confidence tiers.
- Set up QGIS, GDAL, GRASS and PostGIS. Reproject everything to metres (EPSG:32629/32630).
- Build the first cost surface for the pilot province.

**Prove**

- A random sample of 30 douars has been checked on satellite imagery.
- Every layer is in the same coordinate system.
- The pilot cost surface looks plausible on a known slope.

**Learn:** QGIS basics, CRS, vector vs raster, DEM → slope.

**Deliverable:** clean pilot layers, village points with confidence, first cost surface.

---

## Week 2 — Access engine and R1

**Build**

- Run the access surfaces for road, primary school, health centre and hospital.
- Compute the two-leg trip: walk to the road, then drive to the service.
- Add summer and one winter scenario.
- Compute E2SFCA capacity scores.
- Build the per-douar feature table.
- Train the M1 baseline (LightGBM) and produce R1: access times, isolation score, need vector, reasons and confidence.
- Publish the first isolation map.

**Prove**

- Compare 10–20 computed times with phone calls or field contacts.
- Compare commune-level road distances with HCP's "distance to paved road".
- The top 20 douars make sense to a local expert.

**Learn:** GDAL/GRASS, `r.walk`, spatial join and raster sampling.

**Deliverable:** R1 for the region (or the pilot), with a first map.

---

## Week 3 — R2 and dashboard

**Build**

- Generate candidate sites: slope, flood, roads, land, protected areas.
- Train M2 (site suitability).
- Run the optimizer (MCLP / p-median) with a budget and an equity rule.
- Produce three plans: efficient, balanced, equity-first.
- Build the dashboard: map, village card, budget slider, one-page brief.
- Finalize the R2 contract.

**Prove**

- The selected sites are physically plausible.
- A planner can explain the trade-off between the three plans.
- The dashboard runs on the pilot province and the full region.

**Learn:** OR-Tools, scenario UI.

**Deliverable:** R2 scenario + dashboard v1.

---

## Week 4 — Validation, report, pitch

**Build**

- 20–40 field interviews (teachers, health workers, associations, drivers).
- Sensitivity analysis: thresholds ±15 min, winter ±30%, capacity proxies ±30%, weights ±20%, budget ±20%.
- Method page, model cards, limitations.
- Final report and a 10-minute pitch.

**Prove**

- The headline number survives external and field validation.
- The tool is usable by a non-author.
- The limits are stated honestly.

**Rule:** feature freeze at the end of Week 3. Week 4 is fix, validate and explain. Do not add features.

**Deliverable:** final report, validated maps, demo, pitch.

---

## Optional — R3 convoy (after the core)

Only if R1, R2 and the dashboard are stable.

- Use the R1 priority score + vulnerability + road passability.
- Route with OR-Tools.
- Present it as a prototype, not a core claim.

If time is short, cut in this order: **R3 → Pareto frontier → hospital tier → extra winter scenario**. Never cut the confidence layer or the limitations.

---

## Roles

| Role | Owns | Deliverable |
|---|---|---|
| **Spatial / ML lead** | Access engine, cost surface, M1 | Surfaces, R1, model card |
| **ML / OR lead** | M2, optimizer, optional R3 | R2, R3, model cards |
| **Backend / data lead** | Pipeline, PostGIS, API, reproducibility | Reproducible pipeline, API |
| **Frontend lead** | Dashboard, maps, scenario UI | Demo |
| **Design / product lead** | UX, narrative, visuals, pitch | Deck, demo script |
| **Field validation (optional)** | 20–40 interviews, local contacts | Validation report |

The access engine is the largest engineering task. The backend and spatial leads should own it together. It is not "just preprocessing".

---

## Definition of done

- R1 for every douar, with a confidence level.
- R2 for at least one facility type, with three plans.
- A dashboard that runs a scenario end to end.
- A validation sample and a sensitivity analysis.
- A method page and an honest limitations section.
- A 10-minute pitch that a non-author can deliver.

---

## Main risks

| Risk | Impact | Mitigation |
|---|---|---|
| Village geolocation is wrong | High — every result inherits the error | OSM + satellite clusters + field check; confidence tiers |
| OSM tracks are incomplete | High — isolation is overstated | Compare with HCP road distance; field sample |
| Winter factors are guesses | High — the winter story collapses | Present ranges; calibrate with local testimony |
| Scope too large | High — nothing is finished | Feature freeze; cut R3 first |
| Facility capacity is missing | Medium — E2SFCA is a proxy | Type-based proxies; sensitivity |
| Raster computation is slow | Medium — demo stalls | Multi-source surfaces, tiling, caching |

---

## What to prove each week

| Week | Question the jury will ask | Evidence |
|---|---|---|
| 1 | Can you trust the data? | 30 visually checked douars, one CRS, a pilot surface |
| 2 | Are the times real? | 10–20 field comparisons, HCP road-distance check |
| 3 | Would a planner use it? | A live scenario, three plans, a one-page brief |
| 4 | Do you know the limits? | Validation sample, sensitivity, stated limitations |
