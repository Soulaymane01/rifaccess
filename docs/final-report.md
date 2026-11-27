# RifAccess — final report draft

**Project:** RifAccess / SihaMap, Datathon Data-Territoires 2026
**Region:** Tanger-Tétouan-Al Hoceima
**Pilot:** Chefchaouen province
**Date:** 2026-11-24
**Validation status:** **desk-validated only** — no field visits, no interviews.

---

## 1. Executive summary

RifAccess is a decision tool for rural service placement. It combines a GIS
access engine, a village-level access diagnosis (R1/M1), a site-suitability
model (M2) and a constrained optimizer (R2). The pilot covers **792 douars**,
**27 communes** and **349,519 people** in Chefchaouen.

The central finding is that **distance is not access**. In the pilot, **90.6%**
of the population passes the classic “has a facility in the douar” test, but
only **60.7%** is within **60 minutes** of a health centre in winter. That is a
**29.9 pp Isolation Gap**. Restricting to high-confidence village locations —
the decision-grade subset — the gap is **22.7 pp**. We report **22.7 pp** as the
headline and 29.9 pp as the all-douar sensitivity.

At the 60-minute line, **52,980 people** are beyond care. The optimizer shows
that this gap cannot be closed by a few new buildings alone: at 4 M MAD per
health centre, the best 12 M MAD portfolio reaches about **10,400** of them and
leaves **43,272** beyond 60 minutes. R2 is a **prioritisation tool**, not a
universal coverage machine.

The second finding is a trade-off, not a single answer. At 8 M MAD:

| Plan | Total gain | People reached | Equity group newly covered |
|---|---:|---:|---:|
| Efficient | **+2.41 pp** | **8,440** | 0 |
| Balanced | +1.77 pp | 6,192 | 985 |
| Equity-first | +0.69 pp | 2,397 | **1,519** |

The cheapest coverage is not the fairest coverage. The tool makes that choice
explicit instead of hiding it in a single ranking.

Sensitivity analysis shows the **direction** of these results is robust to
±15 min thresholds, ±20% budget and cost, and alternative demand weights. The
**exact site coordinates** are not robust: they move with the scenario. We
therefore present sites as **options under a stated scenario**, not as a fixed
recommendation.

The R2 equity group is **vulnerability ∩ EARI**: 38 douars / 13,295 people, with a
24.04% baseline 60-min coverage. R2 primary siting uses **all 792 douars**. A high-confidence-only sensitivity
raises the 60-min baseline to 89.98% but removes **135,901 people (39%)**,
including the most isolated villages; it understates the need. At 8M/60, the equity-first
site pair is unchanged (Tizgane, Bni Smih), so the equity result is robust; the
efficiency result is not.

The same method extends to **primary schools**, using the same tier-agnostic
travel-time matrix, the official 151-school inventory and the HCP **7–12**
cohort. At **30 min** in winter, **58.6%** of school-age children are covered;
**19,532** are beyond. At 4 M MAD / 30 min, the efficient plan reaches **1,235
children**, balanced **906**, and equity-first **404** — but equity-first
covers **179 equity-group children** vs 98 for balanced and 0 for efficient.

---

## 2. Problem and scope

Rural service planning in the Rif faces three linked problems:

1. **Sparse, scattered demand.** Douars are small and dispersed; a facility
   that exists on paper may be hours away in winter.
2. **Distance is a poor proxy for time.** Slope, road surface, season and the
   walk to the road dominate. A straight-line map overstates access.
3. **Efficiency and equity conflict.** The population-maximising portfolio is
   rarely the one that reaches the most vulnerable.

Scope of this pilot:

- **In:** health-centre placement (R2), village access diagnosis (R1), site
  suitability (M2), scenario trade-offs, desk validation.
- **Out:** hospital planning, staffing and capacity, legal land acquisition and
  forest tenure, field validation, convoy routing (optional R3 add-on).
  Protected areas and the JRC 100-year flood are applied to new sites.

---

## 3. Data

| Layer | Content | Use |
|---|---|---|
| HCP RGPH 2024 | 3,017 douars, population, households, vulnerability | demand |
| OSM / HOT | roads, facilities, commune boundaries | network and facilities |
| Copernicus GLO-30 | 30 m DEM | slope, walk speed |
| HCP distances | paved/carrossable road, school, health | external check |
| Geolocation | OSM names + building clusters, confidence tiers | village points |

Pilot counts: **146 communes** in the region, **792 douars** and **27 communes**
in Chefchaouen, **1,522 facilities** in the regional bundle, **65 health
centres** in the pilot.

Every village point carries a confidence tier: **454 high**, **126 medium**,
**212 low**. Low-confidence points are a centroid fallback, not a surveyed
location; they are reported separately and excluded from primary claims.

---

## 4. Method

### 4.1 Access engine

Two-leg trip:

1. **Walk** from the douar to the road network using an anisotropic Tobler
   speed on the 30 m DEM (tortuosity 1.25, 8 nearest gateways).
2. **Drive** on the OSM road graph with class-based speeds and surface
   penalties, using Dijkstra.

Seasons: summer, winter moderate (walk ×1.5), winter severe (walk ×2.2). The
pilot produces **5 service tiers × 3 seasons**. The site×douar matrix uses the
same network: **523 sites × 792 douars = 414,216 rows**, no missing values,
validated against Stage 05 at a **0.0024 min** median difference.

### 4.2 R1 — access diagnosis

For each douar:

- observed travel time per service and season;
- **RAI** (classic: facility in the douar; time-based: within the threshold);
- **Isolation Gap** = classic RAI − time RAI;
- composite **isolation score** and reason codes;
- E2SFCA capacity score (two-step floating catchment).

### 4.3 M1 — village access model

LightGBM regressor for winter health-centre time. Features: terrain, road
distance, population context, settlement context, commune. Validation is
**spatial**: GroupKFold by commune (5 folds), not random CV. An 80% prediction
interval is reported per douar.

M1 is a **GIS surrogate**, not ground truth. It is used to generalize and to
quantify uncertainty, not to replace the network calculation.

### 4.4 M2 — site suitability

Presence model on **65 existing health centres** vs **320 pseudo-absences**
(feasible sites >2 km from any health centre). Features: slope, elevation, road
and paved-road distance, population within 5/10/15 km, distance to the nearest
douar and commune centroid. Distance to the nearest existing health centre is
excluded (leakage).

**Spatial CV AUC 0.954 / AP 0.814.** The score is a **feasibility prior**, not an
optimality label: existing facilities were not placed by an optimizer. It is
**not used as a gate** for new sites.

### 4.5 R2 — constrained placement

Maximal covering location problem (MCLP) with:

- demand = population × (1 + 0.5 × vulnerability percentile), uncovered only;
- budget: 4 / 8 / 12 M MAD;
- cost: **4 M MAD per health centre [ASSUMPTION]**;
- threshold: 60 / 90 / 120 min winter;
- equity: vulnerability ∩ EARI (38 douars / 13,295 people), with balanced and equity-first variants;
- **one site per commune**;
- candidate sites: 1 km grid, slope ≤15%, road ≤2 km, population within 5 km
  ≥1,000 → **523 feasible**. Stage 05c excludes 26 protected-area and 17
  JRC 100-year-flood sites; **480 are eligible** (**456 new** after excluding
  sites within 1 km of an existing centre).

---

## 5. Results

### 5.1 R1 — the confidence-aware gap

| Population | Classic RAI | Time RAI summer | Time RAI winter | Winter gap |
|---|---:|---:|---:|---:|
| All 792 douars | 90.6% | 72.7% | 60.7% | **29.9 pp** |
| High-confidence 454 | 91.3% | 77.8% | 68.6% | **22.7 pp** |

The low-confidence tier drives the larger figure: it has a **negative** HCP
distance correlation, and the top-20 isolation ranking overlaps only **7/20**
between the all-douar and high-confidence lists. The high-confidence gap is the
defensible headline.

**People beyond 60 min (winter):** 52,980 (15.2% of the pilot population).

### 5.2 M1 — how much to trust the surrogate

| Tier | n | MAE (min) | R² | 80% interval coverage |
|---|---:|---:|---:|---:|
| All | 792 | 15.4 | 0.46 | 79.8% |
| High | 454 | 13.2 | 0.53 | 81.9% |
| Low | 212 | 21.5 | 0.39 | 75.5% |

Mean interval width: **43.7 min**. The model is useful for ranking and for
showing uncertainty; it is not a substitute for the observed network time.

### 5.3 M2 — feasible sites

523 feasible sites; 480 eligible after constraints; top drivers are distance to paved road, distance to commune
centroid, road distance, slope, distance to the nearest douar. The model is a
descriptive prior; the optimizer makes the normative choice.

### 5.4 R2 — the 60-minute trade-off

At 60 min, 84.84% are covered and **52,980** are beyond. At 90 min, 94.68%
(18,600 beyond); at 120 min, 98.33% (5,832 beyond). **60 min is the binding
threshold.**

8 M MAD portfolios:

| Plan | Sites | Coverage gain | People reached | MAD/person | Equity-group newly covered | Equity-group coverage |
|---|---|---|---:|---:|---:|---:|
| Efficient | Mansoura, Ouaouzgane | **+2.41 pp** | **8,440** | 948 | 0 | 24.04% |
| Balanced | Mansoura, Tizgane | +1.77 pp | 6,192 | 1,292 | 985 | 31.45% |
| Equity-first | Tizgane, Bni Smih | +0.69 pp | 2,397 | 3,338 | **1,519** | **35.46%** |

Even 12 M MAD efficient reaches 9,708 and leaves **43,272** beyond 60 min. The
gap needs a mix of facilities, upgrading existing ones, mobile services and
transport — not buildings alone.

### 5.5 Sensitivity — direction robust, coordinates not

| Variation | Effect on the conclusion |
|---|---|
| Threshold 45 / 60 / 75 min | Same plan ordering; sites move (Jaccard 0–0.33) |
| Budget ±20% | 1 vs 2 sites; direction holds |
| Cost ±20% | 1 vs 2 sites; **cost is the most consequential assumption** |
| Vulnerability weight 0.25–0.75 | **Identical** portfolios |
| Equal douar weights | Efficient sites move; **equity sites unchanged** |
| Summer vs winter | Smaller gain; same direction |
| High-confidence-only demand | Removes 135,901 people (39%); efficient +2.96 pp / 6,331; **equity sites unchanged** |
| Equity group Q5 vs intersection | Same 8M/60 plan; intersection baseline **24.0%** vs Q5 **83.2%** |

Full detail: `sensitivity.md`.

### 5.6 School extension — a large gap

Primary-school access at **30 min** winter, HCP 7–12 demand:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 12,727 | 27.0% | 34,483 |
| **30 min** | **27,678** | **58.6%** | **19,532** |
| 45 min | 36,975 | 78.3% | 10,235 |

4 M MAD / 30 min portfolios:

| Plan | Gain | Children reached | MAD/child | Equity children newly covered |
|---|---:|---:|---:|---:|
| Efficient | **+2.62 pp** | **1,235** | 3,238 | 0 |
| Balanced | +1.92 pp | 906 | 4,413 | 98 |
| Equity-first | +0.86 pp | 404 | 9,900 | **179** |

Schools are more dispersed than health centres, and the 30-min walking
threshold is stricter. Even 6 M MAD efficient leaves **17,861 children** beyond
30 min. Full detail: `school-siting.md`.

---

## 6. What the tool is, and is not

**It is:**

- a transparent access diagnosis with confidence tiers;
- a scenario generator that exposes efficiency–equity trade-offs;
- a prioritisation aid for planners;
- reproducible: every table comes from a script in `pipelines/`; the
  CP-SAT portfolios use one worker and seed 42, so the selected sites are
  repeatable.

**It is not:**

- ground truth — desk validation only;
- a construction plan — no legal land/forest, staffing or capacity constraints;
  flood/protected areas are applied, forest/river are proxies;
- a demand forecast;
- a substitute for local knowledge;
- a claim that the selected coordinates are optimal in reality.

---

## 7. Recommendation

1. **Use the high-confidence headline: 22.7 pp**, with 29.9 pp as the
   all-douar sensitivity. Do not mix them.
2. **Use 60 min as the policy line.** 90 and 120 min are near saturation.
3. **Present three plans, not one.** Default demo: balanced 8M/60 for health;
   balanced 4M/30 for schools. Policy option: equity-first. Efficiency
   benchmark: efficient.
4. **Use EARI as the R1 priority/display index** and **vulnerability ∩ EARI** as the health R2 equity group; keep the old isolation score as the reference.
5. **Treat sites as options.** State the threshold and cost with every map.
6. **Use 30 min as the school policy line.** 58.6% of the HCP 7–12 cohort is
   within it; 19,532 are still beyond, at a stricter threshold than health.
7. **Collect the missing constraints before construction:** capacity/staffing/
   classrooms, legal land/forest tenure, and a field check of the selected
   sites. Flood and protected areas are already constrained.
8. **Do not overclaim.** The model is a surrogate; the matrix is network-based,
   not field-observed; school demand is the HCP 7–12 cohort, allocated by
   under-15 share. School times correlate only weakly with HCP self-reported
   distance (Spearman **0.081**), so school access is not externally validated.

---

## 8. Reproducibility

```bash
# environment
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt

# pipeline (pilot)
.venv/bin/python pipelines/05_access.py
.venv/bin/python pipelines/06_features.py
.venv/bin/python pipelines/07_m1.py
.venv/bin/python pipelines/08_desk_validation.py
.venv/bin/python pipelines/09_sites.py
.venv/bin/python pipelines/10_m2_suitability.py
.venv/bin/python pipelines/11_optimize.py
.venv/bin/python pipelines/12_sensitivity.py
.venv/bin/python pipelines/13_handoff.py
.venv/bin/python pipelines/14_school_siting.py

# checks
make test
```

Key artifacts:

| Artifact | Content |
|---|---|
| `docs/desk-validation.md` | R1/M1 confidence-aware validation |
| `docs/m2-siting.md` | candidate sites and M2 |
| `docs/r2-scenarios.md` | 27 R2 scenarios |
| `docs/sensitivity.md` | robustness analysis |
| `docs/school-siting.md` | primary-school extension and trade-offs |
| `docs/engineering-evidence.md` | model and algorithm selection evidence; executed notebooks |
| `output/handoff/` | stable dashboard/API contract (health + school) |
| `output/tables/r2_plans.csv` | scenario table |
| `output/maps/r2_plans.png` | balanced 8M/60 map |

---

## 9. Ten-minute pitch outline

| # | Slide | Message |
|---|---|---|
| 1 | Hook | **52,980 people** in one province are more than an hour from a health centre in winter. |
| 2 | Problem | Distance lies. 90.6% “have” a facility; only 60.7% can reach one in an hour. |
| 3 | Data | 3,017 douars, 792 in the pilot; every point has a confidence tier. |
| 4 | Access engine | Walk + road, Tobler + Dijkstra, three seasons — not straight lines. |
| 5 | R1 | **22.7 pp** high-confidence gap; 29.9 pp all-douar is a sensitivity. |
| 6 | M1 | Surrogate with an 80% interval; honest about low-confidence villages. |
| 7 | M2 | 523 feasible / 480 eligible sites; AUC 0.954; a prior, not a gate. |
| 8 | R2 | 8M trade-off: **+8,440 people** vs **+1,519 vulnerable** — pick your value. |
| 9 | Sensitivity | Direction is robust; coordinates are a scenario. |
| 10 | Ask | Capacity, legal land/forest and field checks; then the dashboard turns scenarios into decisions. |

**Closing line:** *the trade-off is robust; the coordinates are a scenario, not a
certainty.*

**60-second version:** In Chefchaouen, 90.6% of people “have” a health centre by
the classic distance test, but only 60.7% can reach one within an hour in
winter — a 22.7 pp gap on high-confidence villages. We built a full pipeline
from terrain and roads to village diagnosis, a suitability model and a
budget-constrained optimizer. At 8 M MAD, the efficient plan reaches 8,440
people but no extra equity-group people; the equity-first plan reaches 1,519
equity-group people but only 2,397 in total. The same method shows that only
58.6% of school-age children are within 30 min of a primary school. The tool makes the
efficiency–equity choice visible. It is desk-validated, not field-validated,
and the selected sites are options under a scenario.

---

## 10. Limitations

- **No field validation.** No visits, interviews or ground checks.
- **Low-confidence geolocation** is a centroid fallback and is not
  decision-grade for location. R2 primary siting still uses all demand points
  (D-015); high-confidence-only is a sensitivity and understates the need.
- **No capacity constraint.** A facility covers all demand within the threshold;
  staffing and beds are not modelled. A relative capacity-pressure diagnostic is
  in `docs/capacity.md`; it is not a hard constraint. Flood/protected areas are
  included.
- **No legal land-tenure or forest-domain layer.** Flood (JRC 100/500-year)
  and protected areas are now included; forest/river are proxies.
- **Cost is an assumption** (4 M MAD capital per health centre), and the result
  is lumpy around it.
- **One site per commune**, 1 km candidate grid — a modelling choice.
- **M1 is a surrogate**, and its 80% interval is wide (43.7 min).
- **The matrix is network-validated, not field-observed.**
- **School demand is the HCP 7–12 cohort**, allocated by under-15 share; 164 douars have
  imputed age shares.
- **One-factor-at-a-time sensitivity**; interactions are not explored.
