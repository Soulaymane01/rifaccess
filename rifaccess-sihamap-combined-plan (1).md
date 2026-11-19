# RifAccess: Isolation × Health Access in the Rif

**Combined project plan: RifAccess (rural isolation) + SihaMap (healthcare access)**
Datathon Data-Territoires 2026, pilot region: Tanger-Tétouan-Al Hoceima (TTA)
Version 2.0, October 2026

> Figures about prices, costs and effects are working assumptions marked **[VERIFY]**.

---

## 1. Why combine the two projects

The two ideas answer the same question from two angles, and each fixes the other's weakness.

| | RifAccess (your document) | SihaMap (my earlier plan) |
|---|---|---|
| **Strength** | Douar-level resolution; terrain, tracks and winter are modeled; very original | Clear decision output: capacity-aware health access and "where to place a facility" optimizer |
| **Weakness** | Stops at "time to a road", which can feel abstract to a jury | Routes only over the mapped road network, so it misses the last kilometer from the douar to the road, which is exactly where the Rif is isolated |
| **Contribution to the merge** | The **access engine** (cost surface, walking time, seasons) | The **health layer** and the **optimizer** (capacity, vulnerability, placement) |

**Merged idea in one sentence:** *Measure how long it really takes a Rif douar to reach a road, a school and a health center (walking over terrain, then driving on roads, in summer and in winter), then tell decision-makers whether a new track or a new facility would help the most people.*

The merge also gives you a stronger story: roads are a means, health is the human consequence. "This douar is 2 km from a road on paper, but 1h20 from the nearest health center in winter" is a finding a jury remembers.

---

## 2. Problem statement

### 2.1 Problem
Rural access is measured with distances and ratios that hide the real barriers:
- **Distance is not time:** slopes, streams and unpaved tracks change travel time by multiples.
- **The first kilometer is invisible:** the path from the douar to the nearest drivable road is often an unmapped earth track.
- **Seasons are ignored:** a track passable in summer may be closed after heavy winter rain.
- **Roads and services are planned separately:** nobody compares "build a track" against "place a clinic or mobile unit" on the same scale.

### 2.2 Main research question
> Which douars and communes of TTA are truly isolated when access is measured as real travel time (terrain, track condition, winter weather) to a road, a school and a health center, and what is the most effective investment to reduce that isolation: a new track or new service capacity?

### 2.3 Sub-questions
1. What is the median and the distribution of walking time from a douar to the nearest drivable road, in summer and in winter?
2. How many people are more than 30, 60 and 90 minutes from a road, a school, a health center and a hospital?
3. Which communes combine isolation **and** low service access (the double burden)?
4. Among candidate interventions (upgrading a specific track, adding a facility, a mobile clinic), which gives the largest gain per unit of cost?

---

## 3. Solution: three layers

```
Layer A: ACCESS ENGINE       Layer B: HEALTH & SERVICES       Layer C: DECISION
(from RifAccess)             (from SihaMap)                   (merged)
cost surface + Tobler  →     two-leg trip to school,    →     priority score +
walk time douar→road         health center, hospital          two simulators + optimizer
summer / winter scenarios    capacity-aware (E2SFCA)          + dashboard
                             vulnerability weighting
```

### Layer A: Access engine
- Cost surface from the digital elevation model (slope), land cover and rivers.
- Walking speed from Tobler's hiking function, adjusted by surface type.
- Least-cost path (Dijkstra) from each douar to the nearest drivable road.
- Winter scenarios: mud multiplier on earth tracks and paths, penalty for stream crossings (moderate and severe winter).

### Layer B: Health and services (two-leg trip)
- **Leg 1:** walk from douar to the nearest drivable road (Layer A).
- **Leg 2:** drive on the road network from that point to the nearest school, health center and hospital.
- Total time = leg 1 + leg 2. Winter affects both: leg 1 through the cost surface, leg 2 through unpaved or minor road penalties.
- Capacity-aware access (E2SFCA) so that a crowded facility counts for less.
- Vulnerability weighting: women (maternal care), elderly, poverty indicators from HCP.

### Layer C: Decision layer
- **Priority score** per commune combining population affected, isolation level and service deficit.
- **Simulator 1, new track:** pick a segment, change its class, see the change in people within 30/60 minutes of services.
- **Simulator 2, new facility or mobile clinic:** pick a location, see the coverage gain.
- **Comparison view:** for a given budget, which intervention reaches more people? Uses indicative unit costs that the user can edit **[VERIFY cost sources]**.
- **Optimizer:** maximum coverage / p-median to suggest the best N interventions.

---

## 4. Indicators (clearly defined, so the jury can follow)

| Indicator | Definition |
|---|---|
| **Classic RAI** | Share of rural population within 2 km of an all-season road (World Bank reference, for comparison) |
| **RAI-T (time-based)** | Share of rural population within a time threshold (e.g., 30 min) of a drivable road, by season |
| **Service Access Time** | Total two-leg travel time to the nearest school / health center / hospital |
| **Health Access Index (HAI)** | Capacity-adjusted access score (E2SFCA) to health services, 0 to 100 |
| **Isolation Gap** | Difference between classic RAI and RAI-T, which shows how much the classic indicator hides |
| **Winter Penalty** | Increase in travel time between summer and winter scenarios |
| **Priority Score** | Normalized combination of (population affected × isolation × service deficit × vulnerability), with documented weights and a sensitivity test |

The **Isolation Gap** is your headline method result: "the classic indicator says X% are accessible; our time-based measure says Y%."

---

## 5. Scope tiers (the main risk is trying to do everything)

Your RifAccess document already recommends building in nested versions. The merged project follows the same logic.

| Tier | Content | Target | Status |
|---|---|---|---|
| **Tier 1: Core (must finish)** | Cost surface, walking time douar → road, commune aggregation, map. Plus **health center** as the first service destination (two-leg trip, summer only) | End of week 2 | Mandatory |
| **Tier 2: Standard (the target)** | School and hospital destinations, winter scenarios with sensitivity analysis, capacity-aware HAI, composite index and ranking, first dashboard | End of week 3 | Target for the Nov 30 deliverable |
| **Tier 3: Bonus** | Track-upgrade simulator, facility simulator, optimizer, intervention comparison | Week 4, only if Tier 2 is stable | Demo as "prototype" if unfinished |

**Rule:** freeze new features around **November 20**. A clean Tier 2 beats an unfinished Tier 3. If you must choose one Tier 3 feature, pick the **track-upgrade simulator** (it is the most original and most visual).

---

## 6. Methodology (merged pipeline)

1. **Collect:** commune boundaries, population (RGPH/HCP, WorldPop), roads, tracks, rivers (OSM, HydroSHEDS), DEM (SRTM or Copernicus), land cover (ESA WorldCover), rainfall (CHIRPS), schools and health facilities (OSM, ministries, data.gov.ma).
2. **Clean and harmonize:** one projected coordinate system, deduplicate facilities, standardize facility types, verify commune codes.
3. **Locate douars:** population points from HCP, WorldPop or OSM settlement points. Document the choice, since it affects every result.
4. **Define "drivable road":** filter OSM roads by class and surface, and state which classes count as all-season versus seasonal.
5. **Cost surface:** slope from DEM → walking speed (Tobler) → adjust by land cover and track type → cost raster.
6. **Leg 1:** least-cost path from each douar to the nearest drivable road.
7. **Leg 2:** road-network routing from the road access point to each destination type (OSMnx/NetworkX, or OSRM/Valhalla for speed).
8. **Winter scenarios:** multiply the cost of earth tracks and paths, penalize stream crossings, run moderate and severe cases. Treat these as scenarios, not forecasts.
9. **Aggregate:** douar → commune, population-weighted.
10. **Access scores:** RAI-T, Service Access Time, HAI (E2SFCA), Isolation Gap.
11. **Priority score and ranking.**
12. **Optimization and simulators** (Tier 3).
13. **Validation:** see below.
14. **Dashboard and report.**

### 6.1 Validation (this is where you win rigor points)
- Compare computed times with real times for a sample of douars (teachers, health workers, local associations, drivers).
- Check unmapped paths visually on satellite imagery and in QGIS.
- Sensitivity analysis on the winter factors, slope threshold, speed assumptions and index weights.
- Report uncertainty honestly: show where the model is least reliable (for example, areas with poor OSM coverage).

### 6.2 Honest limitations to state in the report
- The winter factors have no direct ground truth, so calibrate them with local testimonies and present ranges.
- Unmapped tracks may make some isolated douars look slightly better connected than they are.
- Facility capacity data (staff, beds) may be missing, in which case E2SFCA uses a proxy by facility type.
- Walking is the assumed mode on tracks. Mules, motorcycles and informal transport are not modeled.

---

## 7. Data table

| Data | Source | Use | Notes |
|---|---|---|---|
| Boundaries (commune, province) | HCP, data.gov.ma | Aggregation | Check commune codes |
| Population, gender, age, poverty | RGPH (HCP), WorldPop | Weighting, vulnerability | Check commune-level availability **[VERIFY]** |
| Roads, tracks, paths | OpenStreetMap | Road network, drivable road definition | Quality varies in remote areas |
| Schools, health centers, hospitals | OSM, Ministry of Health, Education, data.gov.ma | Destinations | Cross-check and field-verify a sample |
| Terrain | SRTM / Copernicus DEM | Slope | Tile processing for the whole region |
| Rainfall | CHIRPS | Winter scenarios | Use to inform scenario ranges |
| Land cover | ESA WorldCover / Dynamic World | Crossing cost | |
| Rivers | OSM, HydroSHEDS | Stream crossing penalty | |
| Facility capacity | Ministry (if provided at launch), proxies | E2SFCA | Ask at the Nov 2 webinar |

Every dataset must be documented in the report: source, date, license, limits.

---

## 8. Value proposition

**For** regional authorities, communes, health directorates and NGOs **who** must decide where to invest to reduce rural isolation, **RifAccess** is a decision-support tool **that** measures real travel time to roads, schools and health services (by season) and compares the effect of new tracks against new services, **unlike** classic RAI and static ratios, **because** it models terrain, tracks and winter at douar level and links isolation to health outcomes.

Differentiators:
1. Douar-level, terrain-aware travel time (not straight-line distance).
2. Season dimension (summer / winter).
3. Two-leg trip: walking leg plus road leg.
4. Isolation Gap: shows what the classic indicator hides.
5. Roads and services compared on one scale.
6. Open, reproducible code and methodology.

---

## 9. Users, market and business model (condensed)

**Users:** regional health directorate and provincial delegations, regional council and communes (rural roads and local development programs), the Ministry's rural road programs, NGOs (mobile clinics, caravans, school transport), development partners, HCP regional directorate (data partner and amplifier).

**Business model (open-core):**
- Open: methodology, base datasets, public dashboard.
- Paid: regional studies, subscription for updated dashboards and scenario tools, training, support.
- Grants: development partners and foundations (rural access, health equity, digital public goods) **[VERIFY programs]**.

**Illustrative path:** Datathon prototype (2026) → pilot with one regional body and one NGO (H1 2027) → replicate to neighboring regions with the same pipeline (H2 2027 onward). Add market sizing, prices and revenue projections once you have interviews and comparable public tenders **[VERIFY]**. The earlier SihaMap business plan has the detailed tables, and they apply here with "health access" replaced by "rural access and services".

---

## 10. Week-by-week plan

| Dates | Goal | Output |
|---|---|---|
| Now to Nov 1 | Confirm participation, assign roles, set up repo, download OSM, DEM and boundaries for TTA, draft questions for the launch | Repo, raw data folder |
| **Nov 2** | Launch webinar: confirm datasets, formats, licenses, facility capacity availability | Data inventory |
| Nov 2 to 8 | Clean data, define drivable roads, build the cost surface, test on **one pilot province** | Pilot results on 1 province |
| Nov 9 to 15 | Run leg 1 and leg 2 on the whole region (summer), add health center destination | **Tier 1 complete** |
| Nov 16 to 22 | School and hospital destinations, winter scenarios, HAI, composite index, validation sample; prepare mid-term | **Tier 2 core** |
| **Nov 23** | Mid-term evaluation webinar: present Tier 1 results, get feedback | Feedback |
| Nov 24 to 30 | Dashboard, sensitivity analysis, report and code documentation; **submit deliverables** | Deliverables |
| Dec 1 to 13 | Tier 3 bonus (track simulator) if stable; pitch rehearsals | Demo |
| **Dec 14** | Final pitch | |
| **Dec 15** | Awards and closing | |

**Tip:** test everything on one pilot province first. Running the whole region on a 30 m DEM is heavy, so process in tiles or by province, and cache intermediate results.

### Suggested roles (2 to 3 members)
| Role | Focus |
|---|---|
| Spatial analysis lead | Cost surface, least-cost paths, winter scenarios, validation |
| Data engineering lead | Data collection and cleaning, road network, facilities, indices, reproducible pipeline |
| Visualization and product lead | Dashboard, simulators, report layout, pitch |

---

## 11. Risks specific to the merged project

| Risk | Impact | Mitigation |
|---|---|---|
| Scope too large for 4 weeks | High | Tiered plan, feature freeze on Nov 20, pilot on one province first |
| Heavy raster computation | Medium | Tiling, coarser resolution for exploration, cache results |
| Douar locations imprecise | High | Document the source; compare WorldPop and OSM points; sensitivity test |
| Winter factors unvalidated | High | Present as scenarios; calibrate with local testimonies; show ranges |
| Facility data gaps | High | Cross-check sources; field-verify a sample; state limits |
| Index weights look arbitrary | Medium | Documented weights, sensitivity analysis, adjustable weights in dashboard |
| Theme not on the official list | Medium | See section 12 |
| Application status unclear | High | Confirm with forumdata@hcp.ma today or tomorrow |

---

## 12. Fit with the call and a point to check

### Fit with evaluation criteria
| Criterion | Answer |
|---|---|
| Territorial relevance beyond the national picture | Douar-level analysis, coast versus Rif contrast |
| Methodological rigor | Documented pipeline, validation sample, sensitivity analysis, stated limitations |
| Decision-support value | Priority ranking, simulators, intervention comparison |
| Visualization and oral delivery | Maps, dashboard, one headline finding |
| Originality | Time-based RAI, winter dimension, two-leg trip, Isolation Gap, tracks versus services |
| Open data and reproducibility | Public repo, documented methods and data |

### Theme framing
The call lists eight themes, and "Rural Access Index" is **not** one of them. Two safe options:
1. **Frame it under an existing theme:** "Disparités territoriales et développement (urbain/rural)" as the main theme, with "Éducation et santé (accès aux services, déserts sanitaires)" as the second angle. The merged project fits both naturally.
2. **Submit it as a proposed theme.** The call allows argued proposals subject to validation by the organizing committee.

Option 1 is safer. Mention in your note of intent that RAI is the indicator, not the theme.

---

## 13. Pitch story (10 minutes)

| Time | Content |
|---|---|
| 0:00 to 1:00 | One douar: "2 km from a road on paper. 1h20 from a health center in winter." |
| 1:00 to 2:30 | Problem: classic indicators hide the real isolation of the Rif |
| 2:30 to 4:30 | Method in a picture: terrain → cost surface → walk + drive → seasons |
| 4:30 to 6:30 | Findings: Isolation Gap, number of people beyond 30/60/90 minutes, double-burden communes |
| 6:30 to 8:00 | Decision tool: live demo of the ranking and one simulator |
| 8:00 to 9:00 | Rigor: validation and sensitivity, honest limits |
| 9:00 to 10:00 | Impact and next step: pilot with the regional authorities |

Likely jury questions: How did you validate winter times? How reliable are the douar locations? Why these weights? How would a commune use this tomorrow?

---

## 14. Immediate next steps

1. Confirm your application status with the HCP regional directorate (forumdata@hcp.ma, +212 5 39 94 06 98).
2. Decide the theme framing for the note of intent (section 12).
3. Create the repo and download TTA data (OSM extract, DEM tiles, boundaries).
4. Pick the **pilot province** and run a first cost-surface prototype on it.
5. Prepare questions for the Nov 2 webinar: douar locations, health and school datasets, facility capacity, licenses.
6. Line up 5 to 10 local contacts (teachers, health workers, associations) for validation.
