# RifAccess — Chefchaouen pilot final report (draft)

**Project:** RifAccess / SihaMap, Datathon Data-Territoires 2026
**Region:** Tanger-Tétouan-Al Hoceima
**Pilot:** Chefchaouen province
**Date:** 2026-11-24
**Last data update:** 2026-11-28 (zero-fallback revision)
**Validation status:** **desk-validated only** — no field visits, no interviews.

> **Scope:** this report covers the **Chefchaouen pilot** (792 douars, 580 located,
> 27 plans), which is the detailed methodological validation. The TTH-wide
> 8-province product uses different numbers. Use
> [canonical-numbers.md](canonical-numbers.md) for the official TTH figures and
> [../RUN_GUIDE.md](../RUN_GUIDE.md) to run the full product.

---

## 1. Executive summary

RifAccess is a decision tool for rural service placement. It combines a GIS
access engine, a village-level access diagnosis (R1/M1), a site-suitability
model (M2) and a constrained optimizer (R2). The pilot covers **792 douars**
(580 located, 212 unlocated), **27 communes** and **349,519 people** in
Chefchaouen.

The central finding is that **distance is not access**. Across the 580 located
douars, **91.8%** of the population passes the classic “has a facility in the
douar” test, but only **65.7%** is within **60 minutes** of a health centre in
winter. That is a **26.1 pp Isolation Gap**. Restricting to high-confidence
village locations — the decision-grade subset — the gap is **22.7 pp**. We
report **22.7 pp** as the headline and 26.1 pp as the all-located sensitivity.
The 212 unlocated douars (85,688 people) have no coordinates and are reported
separately; they are not counted as covered or uncovered.

At the 60-minute line, **38,534 located people** are beyond care. The optimizer
shows that this gap cannot be closed by a few new buildings alone: at 4 M MAD
per health centre, the best 12 M MAD portfolio reaches **13,087** of them and
leaves **25,447** beyond 60 minutes. R2 is a **prioritisation tool**, not a
universal coverage machine.

The second finding is a trade-off, not a single answer. At 8 M MAD:

| Plan | Total gain | People reached | Equity group newly covered |
|---|---:|---:|---:|
| Efficient | **+3.49 pp** | **9,198** | 928 |
| Balanced | +3.49 pp | 9,198 | 928 |
| Equity-first | +1.88 pp | 4,969 | **1,462** |

The cheapest coverage is not the fairest coverage. The tool makes that choice
explicit instead of hiding it in a single ranking.

Sensitivity analysis shows the **direction** of these results is robust to
±15 min thresholds, ±20% budget and cost, and alternative demand weights. The
**exact site coordinates** are not robust: they move with the scenario. We
therefore present sites as **options under a stated scenario**, not as a fixed
recommendation.

The R2 equity group is **vulnerability ∩ EARI**: 29 douars / 9,697 people, with a
29.88% baseline 60-min coverage. R2 primary siting uses **all 580 located
douars**. A high-confidence-only sensitivity raises the 60-min baseline to
87.22% but removes **126 medium-confidence douars / 50,213 located people**,
including part of the most isolated population; it understates the need. At
8M/60, the equity-first site pair is unchanged (Bni Smih, Bni Mansour), so the
equity result is robust; the efficiency result is not.

The same method extends to **primary schools**, using the same tier-agnostic
travel-time matrix, the official 151-school inventory and the HCP **7–12**
cohort in 580 located douars. At **30 min** in winter, **62.6%** of school-age
children are covered; **13,383** are beyond. At 4 M MAD / 30 min, the efficient
plan reaches **1,088 children**, balanced **756**, and equity-first **307** —
but equity-first covers **298 equity-group children** vs 217 for balanced and 0
for efficient.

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
in Chefchaouen, **1,502 facilities** in the regional bundle, **64 health
centres** in the pilot (33 with coordinates).

Every village point carries a confidence tier: **454 high**, **126 medium**,
**212 unlocated**. The 212 unlocated douars (85,688 people) have no coordinates:
they are reported separately and excluded from primary claims, never imputed
from a commune centroid.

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
same network: **511 sites × 580 located douars = 296,380 rows**, no missing
values, validated against Stage 05 at a **0.0023 min** median difference (max
0.005 min).

### 4.2 R1 — access diagnosis

For each douar:

- observed travel time per service and season;
- **RAI** (classic: facility in the douar; time-based: within the threshold);
- **Isolation Gap** = classic RAI − time RAI;
- composite **isolation score** and reason codes;
- E2SFCA capacity score (two-step floating catchment).

### 4.3 M1 — village access model

Ridge(alpha=1.0) regressor for winter health-centre time, after median
imputation and standardisation. Features: terrain, road distance, population
context, settlement context, commune. Validation is **spatial**: GroupKFold by
commune (5 folds), not random CV. An 80% prediction interval is reported per
douar. Ridge wins the honest 580-douar comparison on MAE, R² and rank; LightGBM
is retained as a benchmark in the evidence notebook.

M1 is a **GIS surrogate**, not ground truth. It is used to generalize and to
quantify uncertainty, not to replace the network calculation.

### 4.4 M2 — site suitability

Presence model on **33 located health centres** vs **320 pseudo-absences**
(feasible sites >2 km from any health centre). Features: slope, elevation, road
and paved-road distance, population within 5/10/15 km, distance to the nearest
douar and commune centroid. Distance to the nearest existing health centre is
excluded (leakage).

**Spatial CV AUC 0.934 / AP 0.650.** The score is a **feasibility prior**, not an
optimality label: existing facilities were not placed by an optimizer. It is
**not used as a gate** for new sites.

### 4.5 R2 — constrained placement

Maximal covering location problem (MCLP) with:

- demand = population × (1 + 0.5 × vulnerability percentile), uncovered only, on the 580 located douars;
- budget: 4 / 8 / 12 M MAD;
- cost: **4 M MAD per health centre [ASSUMPTION]**;
- threshold: 60 / 90 / 120 min winter;
- equity: vulnerability ∩ EARI (29 douars / 9,697 people), with balanced and equity-first variants;
- **one site per commune**;
- candidate sites: 1 km grid, slope ≤15%, road ≤2 km, population within 5 km
  ≥1,000 → **511 feasible** (493 new; 18 within 1 km of an existing centre).
  Stage 05c excludes 20 protected-area and 17 JRC 100-year-flood sites;
  **474 are eligible**, and **457 are both new and eligible**.

---

## 5. Results

### 5.1 R1 — the confidence-aware gap

| Population | Classic RAI | Time RAI summer | Time RAI winter | Winter gap |
|---|---:|---:|---:|---:|
| All located (580) | 91.8% | 77.5% | 65.7% | **26.1 pp** |
| High-confidence 454 | 91.3% | 77.8% | 68.6% | **22.7 pp** |
| Medium-confidence 126 | 93.9% | 76.3% | 53.5% | **40.5 pp** |

The medium-confidence tier has the larger winter gap and the wider M1 interval;
the high-confidence gap is the defensible headline. The 212 unlocated douars
have no RAI and are not included in these rates.

**People beyond 60 min (winter, located):** 38,534 (14.6% of the located
population).

### 5.2 M1 — how much to trust the surrogate

| Tier | n | MAE (min) | R² | 80% interval coverage |
|---|---:|---:|---:|---:|
| All located | 580 | 13.9 | 0.58 | 80.0% |
| High | 454 | 13.6 | 0.62 | 81.9% |
| Medium | 126 | 14.8 | 0.39 | 73.0% |
| Unlocated | 212 | — | — | — |

Mean interval width: **45.5 min**. The model is useful for ranking and for
showing uncertainty; it is not a substitute for the observed network time. The
212 unlocated douars have no prediction.

### 5.3 M2 — feasible sites

511 feasible sites; 474 eligible after constraints (457 also new); top drivers
are distance to paved road, distance to commune centroid, road distance, slope
and distance to the nearest douar. The model is a descriptive prior; the
optimizer makes the normative choice.

### 5.4 R2 — the 60-minute trade-off

At 60 min, 85.39% of the located population is covered and **38,534** are
beyond. At 90 min, 97.31% (7,087 beyond); at 120 min, 99.09% (2,388 beyond).
**60 min is the binding threshold.**

8 M MAD portfolios:

| Plan | Sites | Coverage gain | People reached | MAD/person | Equity-group newly covered | Equity-group coverage |
|---|---|---|---:|---:|---:|---:|
| Efficient | Mansoura, Bni Mansour | **+3.49 pp** | **9,198** | 870 | 928 | 39.45% |
| Balanced | Mansoura, Bni Mansour | +3.49 pp | 9,198 | 870 | 928 | 39.45% |
| Equity-first | Bni Smih, Bni Mansour | +1.88 pp | 4,969 | 1,610 | **1,462** | **44.95%** |

Even 12 M MAD efficient reaches 13,087 and leaves **25,447** beyond 60 min. The
gap needs a mix of facilities, upgrading existing ones, mobile services and
transport — not buildings alone.

### 5.5 Sensitivity — direction robust, coordinates not

| Variation | Effect on the conclusion |
|---|---|
| Threshold 45 / 60 / 75 min | Same plan ordering; sites move (Jaccard 0–0.33) |
| Budget ±20% | 1 vs 2 sites; direction holds |
| Cost ±20% | 1 vs 2 sites; **cost is the most consequential assumption** |
| Vulnerability weight 0.25–0.75 | 0.5 and 0.75 identical; 0.25 changes only the efficient site |
| Equal douar weights | **Identical** plans at 8M/60 |
| Summer vs winter | Smaller gain; same direction |
| High-confidence-only demand | Removes 126 douars / 50,213 located people; equity sites unchanged |
| Equity group Q5 vs intersection | Same 8M/60 plan; intersection baseline **29.9%** vs Q5 **81.6%** |

Full detail: `sensitivity.md`.

### 5.6 School extension — a large gap

Primary-school access at **30 min** winter, HCP 7–12 demand:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 11,780 | 32.9% | 24,029 |
| **30 min** | **22,426** | **62.6%** | **13,383** |
| 45 min | 29,385 | 82.1% | 6,424 |

4 M MAD / 30 min portfolios:

| Plan | Gain | Children reached | MAD/child | Equity children newly covered |
|---|---:|---:|---:|---:|
| Efficient | **+3.04 pp** | **1,088** | 3,678 | 0 |
| Balanced | +2.11 pp | 756 | 5,291 | 217 |
| Equity-first | +0.86 pp | 307 | 13,036 | **298** |

Schools are more dispersed than health centres, and the 30-min walking
threshold is stricter. Even 6 M MAD efficient leaves roughly **11,900 children**
beyond 30 min. The 30-min baseline is 62.6% of the 35,809 children in located
douars. Full detail: `school-siting.md`.

---

## 6. What the tool is, and is not

**It is:**

- a transparent access diagnosis with confidence tiers;
- a scenario generator that exposes efficiency–equity trade-offs;
- a prioritisation aid for planners;
- reproducible: every table comes from a script in `pipelines/`; the
  CP-SAT portfolios use one worker and seed 42, so the selected sites are
  repeatable;
- queryable through a read-only RAG assistant that returns sources and exact
  tool outputs; it is an interface layer, not a new model
  ([rag-backend.md](rag-backend.md)).

**It is not:**

- ground truth — desk validation only;
- a construction plan — no legal land/forest, staffing or capacity constraints;
  flood/protected areas are applied, forest/river are proxies;
- a demand forecast;
- a substitute for local knowledge;
- a claim that the selected coordinates are optimal in reality.

---

## 7. Recommendation

1. **Use the high-confidence headline: 22.7 pp**, with 26.1 pp as the
   all-located sensitivity. Do not mix them; report unlocated douars separately.
2. **Use 60 min as the policy line.** 90 and 120 min are near saturation.
3. **Present three plans, not one.** Default demo: balanced 8M/60 for health;
   balanced 4M/30 for schools. Policy option: equity-first. Efficiency
   benchmark: efficient.
4. **Use EARI as the R1 priority/display index** and **vulnerability ∩ EARI** as the health R2 equity group; keep the old isolation score as the reference.
5. **Treat sites as options.** State the threshold and cost with every map.
6. **Use 30 min as the school policy line.** 62.6% of the located HCP 7–12
   cohort is within it; 13,383 are still beyond, at a stricter threshold than
   health.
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
| `docs/rag-backend.md` | read-only RAG assistant: tools, retrieval, streaming and limits |
| `output/handoff/` | stable dashboard/API contract (health + school) |
| `output/tables/r2_plans.csv` | scenario table |
| `output/maps/r2_plans.png` | balanced 8M/60 map |

---

## 9. Ten-minute pitch outline

> **This outline is the Chefchaouen pilot version.** For the TTH-wide pitch,
> replace the pilot hook and pilot R2 numbers with the TTH values in
> [canonical-numbers.md](canonical-numbers.md) (101,810 people beyond 60 min;
> 8 M/60 efficient 28,087 / equity-first 14,251 / 4,591 equity). Keep the same
> method, trade-off and limits narrative. A ready-to-use TTH demo script is in
> [../RUN_GUIDE.md](../RUN_GUIDE.md) section 6.

| # | Slide | Message |
|---|---|---|
| 1 | Hook | **38,534 located people** in one province are more than an hour from a health centre in winter. |
| 2 | Problem | Distance lies. 91.8% “have” a facility; only 65.7% can reach one in an hour. |
| 3 | Data | 3,017 douars, 792 in the pilot (580 located); every point has a confidence tier. |
| 4 | Access engine | Walk + road, Tobler + Dijkstra, three seasons — not straight lines. |
| 5 | R1 | **22.7 pp** high-confidence gap; 26.1 pp all-located; 212 unlocated reported separately. |
| 6 | M1 | Ridge surrogate with an 80% interval; honest about medium-confidence villages. |
| 7 | M2 | 511 feasible / 474 eligible sites; AUC 0.934; a prior, not a gate. |
| 8 | R2 | 8M trade-off: **+9,198 people** vs **+1,462 vulnerable** — pick your value. |
| 9 | Sensitivity | Direction is robust; coordinates are a scenario. |
| 10 | Ask | Capacity, legal land/forest and field checks; then the dashboard turns scenarios into decisions. |

**Closing line:** *the trade-off is robust; the coordinates are a scenario, not a
certainty.*

**60-second version:** In Chefchaouen, 91.8% of located people “have” a health
centre by the classic distance test, but only 65.7% can reach one within an hour in
winter — a 22.7 pp gap on high-confidence villages. We built a full pipeline
from terrain and roads to village diagnosis, a suitability model and a
budget-constrained optimizer. At 8 M MAD, the efficient plan reaches 9,198
people and 928 equity-group people; the equity-first plan reaches 1,462
equity-group people but only 4,969 in total. The same method shows that 62.6%
of located school-age children are within 30 min of a primary school. The tool
makes the efficiency–equity choice visible. It is desk-validated, not
field-validated, and the selected sites are options under a scenario.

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
