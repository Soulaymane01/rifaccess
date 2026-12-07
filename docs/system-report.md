# RifAccess — Chefchaouen pilot: how the ML and decision system works

**Pilot:** Chefchaouen province, Tanger-Tétouan-Al Hoceima, Morocco
**Scope:** data → GIS access engine → M1/R1 → M2 → R2 decision layer → handoff
**Status:** desk-validated prototype, no field visits or interviews
**Date:** 2026-11-25
**Last data update:** 2026-11-28 (zero-fallback revision)

> **Scope:** this report describes the **Chefchaouen pilot**, the detailed
> methodological validation. The TTH-wide 8-province product and its numbers are
> in [tth-ml-scaleup.md](tth-ml-scaleup.md) and
> [canonical-numbers.md](canonical-numbers.md). To run the product, see
> [../RUN_GUIDE.md](../RUN_GUIDE.md).

---

## 1. Executive summary

RifAccess answers a deceptively simple question: **where should a new service go
so that the most isolated people get access first?**

The system is built in four layers:

1. **GIS access engine** — computes realistic travel times from every village to
   every service, using terrain, roads and season.
2. **M1 / R1** — a village access model (M1) and a diagnosis layer (R1) that
   identify who is isolated, from which service, and why.
3. **M2** — a site-suitability model that scores candidate locations for a new
   facility.
4. **R2** — a constrained optimizer that chooses a portfolio of sites under a
   budget and an equity rule.

The important distinction is:

- **M1 is a surrogate**, not ground truth. It estimates access where the GIS is
  incomplete and quantifies uncertainty.
- **M2 is a feasibility prior**, not the decision. It says where a facility is
  plausible, not where it should go.
- **R2 is the normative decision layer.** It chooses sites under explicit
  budget, coverage and equity constraints. The choice is a value judgment, not
  a prediction.

### Headline numbers

| Finding | Result |
|---|---:|
| Population in the pilot | **349,519** |
| Villages (douars) / communes | **792 total / 580 located / 27** |
| Classic RAI (“has a facility”) | **91.8%** |
| Time-based RAI, winter, 60 min | **65.7%** |
| **Isolation Gap, all located** | **26.1 pp** |
| **Isolation Gap, high-confidence only** | **22.7 pp** |
| People beyond 60 min in winter (located) | **38,534** |
| M1 spatial CV | MAE **13.9 min**, R² **0.58**, 80% coverage **80.0%** |
| M2 health spatial CV | AUC **0.934**, AP **0.650** |
| Primary-school baseline, 30 min | **62.6%** of located HCP 7–12 children (official 151 schools, 142 located) |
| Children beyond 30 min | **13,383** |

At 8 M MAD, the health portfolio trade-off is explicit:

| Plan | Coverage gain | People reached | Vulnerable newly covered |
|---|---:|---:|---:|
| Efficient | **+3.49 pp** | **9,198** | 928 |
| Balanced | +3.49 pp | 9,198 | 928 |
| Equity-first | +1.88 pp | 4,969 | **1,462** |

The main recommendation is that the next version should add **capacity
constraints, legal land/forest constraints, a better equity definition, and
uncertainty-aware optimization**. The current system is good at prioritisation;
it is not yet construction-grade.

---

## 2. System at a glance

```mermaid
flowchart TD
    A[HCP RGPH 2024<br/>douars, population, vulnerability] --> D[GIS access engine]
    B[OSM roads and facilities<br/>Copernicus DEM 30 m] --> D
    D --> E[R1 diagnosis<br/>times, RAI, isolation, reasons]
    E --> F[M1 surrogate<br/>spatial CV + 80% interval]
    F --> E
    C[Candidate grid<br/>511 feasible sites] --> G[M2 suitability<br/>presence model]
    D --> H[Site x douar matrix<br/>296,380 times]
    G --> I[R2 optimizer<br/>MCLP + budget + equity]
    H --> I
    E --> I
    I --> J[27 scenarios<br/>plans, sites, trade-offs]
    J --> K[Handoff schema 1.6.0<br/>CSV / JSON]
    K --> L[PostGIS + FastAPI<br/>dashboard]
```

### What each layer answers

| Layer | Question | Output | Nature |
|---|---|---|---|
| GIS access engine | How long does it take to reach each service? | travel times by season/service | measurement, with network assumptions |
| M1 | What is the likely access time where the GIS is missing? | point estimate + 80% interval | surrogate |
| R1 | Who is isolated, from what, and why? | access vector, RAI, gap, score, reasons | diagnosis |
| M2 | Where is a new facility plausible? | suitability score + reasons | feasibility prior |
| R2 | Which portfolio should we choose? | plans, sites, coverage, equity, cost | normative decision |
| Handoff/API | How does the planner use it? | stable tables + endpoints | product interface |

A key architectural choice: **M1 is not an input to the R2 optimizer.** R2 uses
the observed Stage 05 travel-time matrix. M1 supports R1 and future scale-out;
M2 scores candidate sites but is **not used as a gate**. This separation prevents
a model prediction from silently driving a capital decision.

---

## 3. Data layer

### 3.1 Sources and granularity

| Data | Source | Granularity | Used by |
|---|---|---|---|
| Douars, population, households, age shares, vulnerability | HCP RGPH 2024 | douar | M1, R1, M2, R2 |
| HCP distances (paved/carrossable road, school, health) | HCP | douar | M1 features, desk validation |
| Roads, tracks, surfaces | OpenStreetMap | line | access engine, M1, M2 |
| Facilities | MSPS + OSM + Healthsites bundle | point | access engine, M2 |
| Elevation / slope | Copernicus GLO-30, 30 m | raster | access engine, M1, M2 |
| Commune boundaries | OSM `admin_level=8` | polygon | aggregation |
| Site × douar times | Stage 05b | 511 × 580 | R2 |

### 3.2 Scope

- **Region:** 3,017 douars, 146 communes, 8 provinces.
- **Pilot:** Chefchaouen — **792 douars** (580 located), **27 communes**, **349,519 people**.
- **Facilities (regional bundle):** 1,502 (1,282 located).
- **Chefchaouen facilities:** **65 health centres**, **99 HOT/OSM + 151 official MENPS primary schools**, **51 collèges**, **7 hospitals**.
- **Confidence tiers:** 454 high (213,618 people), 126 medium (50,213), 212 unlocated
  (85,688).

### 3.3 Confidence is a first-class attribute

Every village point carries a confidence tier from the geolocation process.
Low-confidence points are a centroid fallback, not a surveyed location.

This matters because the medium-confidence tier behaves differently in validation:

- HCP health-distance correlation: **+0.48** for high confidence,
  **no negative tier** once synthetic points are removed.
- Isolation Gap: **22.7 pp** high-confidence vs **40.5 pp** medium-confidence.
- Top-20 isolation ranking overlap between all and high-confidence: **7/20**.

The system therefore reports high-confidence and all-douar results separately.
R1 claims use the high-confidence figure; R2 keeps all demand for siting, with a
high-confidence-only sensitivity. The rationale is in section 8.

---

## 4. GIS access engine

### 4.1 Two-leg travel time

A village is rarely on the road. The engine models the real trip:

```
total_time(i, s) = min over road gateways g [
    walk(i -> g) + drive(g -> facility) + snap(facility -> g)
]
```

with a direct walking fallback when the facility is less than 3 km away.

- **Walk leg:** anisotropic Tobler speed on the 30 m DEM:

```
v(slope) = 6 * exp(-3.5 * |slope + 0.05|)   km/h
```

  with a tortuosity factor of 1.25 and the 8 nearest road gateways.

- **Drive leg:** Dijkstra on the OSM road graph, with class-based speeds
  (18–75 km/h depending on road type) and surface penalties for unpaved roads.

- **Seasons:** summer, winter moderate (walk ×1.5, road penalties), winter
  severe (walk ×2.2).

### 4.2 Capacity-aware access

Travel time alone assumes a facility is empty. E2SFCA adds a supply-to-demand
ratio and a distance decay:

```
R(j) = S(j) / Σ_k W(t(k,j)) * P(k)
A(i) = Σ_j W(t(i,j)) * R(j)
W(t) = exp(-0.5 * (t/σ)^2)   for t <= t_max
```

Supply is a type-based proxy until official staffing/bed data is available.

### 4.3 Validation

The site × douar matrix contains **296,380 rows** (511 sites × 580 located douars), no
missing values, and matches Stage 05 health-centre times at a **0.0023 min**
median absolute difference (max 0.005). The road graph has **375,832 directed edges** and
**172,570 gateways**.

This is a network validation, not a field validation. The HCP comparison shows a
Spearman correlation of **0.43** on high-confidence douars; the unlocated
tier is negatively correlated, which is why it is not used for primary claims.

---

## 5. M1 — village access model

### 5.1 Purpose

M1 estimates winter travel time to the nearest health centre where the GIS
access engine cannot run, and quantifies the uncertainty. It is a **surrogate
for the GIS**, not a source of truth.

In the Chefchaouen pilot all 580 located douars already have a GIS time, so M1 is used
for validation, uncertainty and scale-out — not to replace the network result.

### 5.2 Data and features

- **Training rows:** 580 located douars; 454 high, 126 medium, 212 unlocated.
- **Missing HCP fields:** 20.7% (small douars are often suppressed).
- **Features:** terrain (elevation, slope, cost surface), population and
  vulnerability, HCP road distances, OSM road distances, spatial context
  (population within 5/10/15 km, commune centroid, commune population/area),
  and geolocation confidence/method.
- **Excluded:** all GIS access times, E2SFCA scores, isolation scores, RAI flags,
  leg times, and direct service distances (`dist_health_centre_km`, school,
  collège, lycée). Those would leak the target.

Two variants are trained:

- **Full:** includes OSM road distances.
- **Strict:** excludes OSM distances, to test dependence on the GIS road layer.

### 5.3 Model and validation

Ridge(alpha=1.0) with a conformal residual interval. Validation is
**spatial GroupKFold by commune** (5 folds), so neighbouring douars cannot leak
into the test set. Random KFold is reported only as a contrast.

| Model | MAE (min) | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 21.0 | 30.0 | 15.9 | −0.05 | −0.15 | −5.8 |
| **Full, spatial CV** | **13.9** | **18.9** | **10.1** | **0.58** | **0.687** | **+0.1** |
| Strict, spatial CV | 20.6 | 28.2 | 15.5 | 0.073 | 0.407 | −0.2 |
| Full, random CV (contrast) | 12.6 | 17.3 | 9.5 | 0.648 | 0.751 | 0.3 |

The conformal 10–90% residual interval covers **80.0%** of observations, with a
mean width of **45.5 min**.

### 5.4 What drives it

Top absolute standardised Ridge coefficients:

| Rank | Feature | |Coefficient| |
|---|---|---:|
| 1 | Summer cost surface | 23.38 |
| 2 | Winter severe cost surface | 17.53 |
| 3 | OSM distance to paved road | 15.16 |
| 4 | OSM distance to carrossable road | 11.59 |
| 5 | Population within 10 km | 8.96 |
| 6 | Confidence score | 7.46 |
| 7 | Population within 15 km | 5.41 |

M1 is primarily a **road-access and terrain-cost model**. Without the OSM road
layer, R² drops from 0.58 to 0.073. That is the honest limit.

### 5.5 What M1 must not be used for

- Do **not** use it to rank the most isolated tail: it underpredicts long
  travel times (>200 min), which are exactly the villages that matter most.
- Do **not** present the point estimate without the 80% interval.
- Do **not** use it as a substitute for the GIS value in the pilot.
- Do **not** use the regional M1 extrapolation outside Chefchaouen for
  decisions: its spatial CV R² is **0.038** and Spearman **0.34** (screening
  only).

---

## 6. R1 — village diagnosis

R1 is the diagnostic layer. It does not choose sites; it explains who is
isolated and why.

### 6.1 Indicators

- **Classic RAI:** a douar is “accessible” if it is within 2 km (straight line)
  of a paved road.
- **Time-based RAI:** accessible if the winter travel time to the service is
  within the policy threshold (60 min for a health centre).
- **Isolation Gap:** classic RAI − time-based RAI. It measures what the classic
  indicator hides.
- **Isolation score (0–100):**

```
d(i,s) = clip( (T(i,s) - τ(s)) / τ(s), 0, 1 )
I(i)   = 100 * ( Σ_s w(s) * d(i,s) ) * (1 + β*v(i)) / (1 + β)
```

  where `T` is travel time, `τ` the threshold, `w` service weights (road 0.15,
  primary 0.15, collège 0.15, health 0.30, hospital 0.25), `v` the vulnerability
  percentile and `β = 0.5`.
- **Flag and reasons:** isolated if the score reaches 60 or health time exceeds
  60 min; reason codes explain which service and by how much.

A second index, **EARI**, is now the R1 priority/display index. It keeps the old
five-service structure, uses the official 151-school access times, adds
seasonal and capacity penalties, and lets vulnerability amplify the result. The
old score remains the reference; EARI adds seasonality/capacity without
overturning the geography (Spearman 0.876). Details: `index-spike.md`.

### 6.2 Results

| Population | Classic RAI | Time RAI summer | Time RAI winter | Winter gap |
|---|---:|---:|---:|---:|
| All 580 located | 91.8% | 77.5% | 65.7% | **26.1 pp** |
| High-confidence 454 | 91.3% | 77.8% | 68.6% | **22.7 pp** |
| Medium 126 | 93.9% | 76.3% | 53.5% | 40.5 pp |
| Unlocated 212 | — | — | — | — |

**Headline: 22.7 pp**, not 26.1 pp. The all-located figure is a sensitivity.

### 6.3 Threshold sensitivity

| Threshold | People beyond | Share |
|---|---:|---:|
| 45 min | 69,527 | 26.4% |
| **60 min** | **38,534** | **14.6%** |
| 75 min | 18,376 | 7.0% |
| 90 min | 7,087 | 2.7% |
| 120 min | 2,388 | 0.9% |

60 minutes is the binding policy line. At 90–120 min the system is close to
saturated.

### 6.4 Equity — an important nuance

Coverage at 60 min by vulnerability quintile:

| Quintile | Population | 60-min coverage | Isolated share |
|---|---:|---:|---:|
| Q1 lowest | 52,152 | 88.3% | 11.7% |
| Q2 | 50,384 | 89.1% | 10.9% |
| Q3 | 58,033 | 85.4% | 14.6% |
| Q4 | 56,911 | 85.8% | 14.2% |
| Q5 highest | 36,098 | 79.5% | 20.5% |

**The gradient is now monotonic:** the highest-vulnerability quintile has the
worst access. The old optimizer used the top vulnerability quintile; the
adopted EARI version uses **vulnerability ∩ EARI** (29 douars / 9,697 people),
which is much more access-deprived (29.9% baseline coverage).

### 6.5 Rank stability

- Top-20 isolation overlap (all located vs high-confidence): **18/20**.
- Top-50 overlap: **38/50**.
- M1 top-20 overlap: **17/20**; top-50: **39/50**.

The ranking is much more stable once the 212 unlocated douars are removed. R1
is usable for diagnosis; the product should still show the confidence tier.

---

## 7. M2 — site suitability

### 7.1 Candidate sites

A 1 km grid inside Chefchaouen (**3,881 cells**) is filtered by:

- slope ≤ 15%,
- distance to a drivable road ≤ 2 km,
- population within 5 km ≥ 1,000.

Result: **511 feasible sites**. **493** are new builds (18 are within 1 km of
an existing health centre). Stage 05c then excludes **20 protected-area** and
**17 JRC 100-year flood** sites, leaving **474 eligible** sites overall and
**457 eligible new** sites. Forest, river-proximity and 500-year flood are
flags.

### 7.2 Health-centre presence model

| Item | Value |
|---|---:|
| Positives | **65** existing health centres |
| Pseudo-absences | **320** feasible sites >2 km from any health centre |
| Features | terrain, road/paved-road distance, population context, douar/commune distance |
| Excluded | distance to nearest existing health centre (leakage) |
| Spatial CV | GroupKFold by commune, 5 folds |
| **AUC / AP** | **0.934 / 0.650** |
| Random CV contrast | 0.983 / 0.937 |

Top drivers: distance to paved road, distance to commune centroid, road
distance, slope, distance to the nearest douar, population within 10 km.

### 7.3 What the score means — and does not mean

Existing health centres were not placed by an optimizer. The model learns
**historical feasibility**, not optimality. Its score is near zero for most
unbuilt sites because they are far from existing facilities.

Therefore:

- The score is a **descriptive prior**.
- It is **not a gate** and not a probability of success.
- The optimizer decides under coverage, budget and equity constraints.

### 7.4 School extension

The same matrix is tier-agnostic: it stores site ↔ douar travel time, so it can
be reused for schools. The school model uses:

- **151 official MENPS primary schools** vs 320 pseudo-absences,
- **460 new candidate sites** (>1 km from an official school), **428 eligible**
  after protected-area/100-year-flood constraints,
- **AUC 0.945 / AP 0.929**,
- the official school access table for all 580 located douars (62.6% covered at 30 min),
- the HCP **7–12 population** by commune, allocated to douars by under-15 share,
- a 30-min policy threshold and 2 M MAD per school,
- a **school EARI** equity group: primary-age need ∩ school EARI (35 douars /
  1,653 children).

This is an extension, not a separate network. It is documented in
`school-siting.md`.

---

## 8. R2 — the decision layer

### 8.1 What goes in

| Input | Source | Role |
|---|---|---|
| Candidate sites | M2 pipeline | feasible locations |
| Site × douar times | Stage 05b matrix | travel time from each site to each douar |
| Demand | HCP population | people to cover |
| Vulnerability | HCP age structure | equity weight |
| Existing access | Stage 05 | baseline coverage |
| Costs / budget | `config/parameters.yml` | scenario inputs |
| Threshold | policy | 60/90/120 min |
| Equity rule | policy | vulnerability ∩ EARI (29 douars / 9,697 people) |
| One site per commune | policy | avoids duplicate facilities |

### 8.2 Formulation

R2 is **not a coordinate-regression model**. It selects from a finite,
feasibility-filtered candidate set, so every output is a real, mappable site.
The model does not invent a location; the optimizer chooses one.

For a threshold `τ`:

```
N(i) = { j : time(i, j) <= τ }          sites that cover douar i
w(i) = population(i) * (1 + 0.5 * vulnerability(i))   on uncovered demand only
x(j) = 1 if candidate site j is selected
y(i) = 1 if douar i is covered
```

Constraints:

```
y(i) <= Σ_{j in N(i)} x(j)              coverage
Σ_j cost(j) * x(j) <= budget            budget
Σ_{j in commune c} x(j) <= 1            one site per commune
Σ_{i in equity} w(i) * y(i) >= α * Σ_{i in equity} w(i)   equity floor
```

Objectives:

- **Efficient:** maximise total weighted coverage.
- **Balanced:** maximise coverage subject to at least 50% of the maximum
  achievable equity coverage.
- **Equity-first:** lexicographic — maximise equity coverage first, then total
  coverage.

The solver is OR-Tools CP-SAT. `equity_first` is implemented as **two solves**:
maximise equity, then constrain equity ≥ optimum and maximise total coverage.
This avoids int64 overflow on a regional demand set.

### 8.3 Scenario grid

- Budgets: **4 / 8 / 12 M MAD**.
- Thresholds: **60 / 90 / 120 min**.
- Objectives: **efficient / balanced / equity-first**.
- Cost: **4 M MAD per health centre [ASSUMPTION]**, capital only.
- One site per commune.
- **27 plans**; primary demand is **all 580 located douars**.

### 8.4 Baseline and 60-minute trade-off

At 60 min:

- Before: **85.39%** covered, **38,534** people beyond.
- 90 min: 97.31% (7,087 beyond).
- 120 min: 99.09% (2,388 beyond).

**60 min is the binding threshold.**

At 8 M MAD:

| Plan | Sites | Coverage gain | People reached | MAD/person | Equity-group newly covered | Equity-group coverage |
|---|---|---|---:|---:|---:|---:|
| Efficient | Mansoura, Bni Mansour | **+3.49 pp** | **9,198** | 870 | 928 | 39.45% |
| Balanced | Mansoura, Bni Mansour | +3.49 pp | 9,198 | 870 | 928 | 39.45% |
| Equity-first | Bni Smih, Bni Mansour | +1.88 pp | 4,969 | 1,610 | **1,462** | **44.95%** |

The cheapest coverage is not the fairest coverage. Balanced coincides with
efficient at 8M because the 50% floor is already met; equity-first gives up
1.61 pp of total coverage to cover 534 more equity-group people.

### 8.5 The ceiling

Even 12 M MAD efficient reaches 13,087 people and leaves **25,447** beyond
60 min. New buildings alone will not close the gap. The decision layer is a
**prioritisation tool**, not a universal coverage machine.

### 8.6 Sensitivity

The **direction** of the trade-off is robust to:

- thresholds 45 / 60 / 75 min,
- budget ±20%,
- cost ±20%,
- vulnerability weight 0.5–0.75 (identical portfolios; 0.25 changes only the efficient site),
- equal douar weighting (identical plans),
- summer vs winter (smaller gain, same direction).

The **exact coordinates** are not robust: they move with ±15 min, and the
portfolio is lumpy at 4 M MAD per site.

**High-confidence-only sensitivity:** excluding the 126 medium-confidence douars
raises the 60-min baseline to 87.22% and shrinks the gap to ~27,300, but removes
**50,213 located people** — including part of the most isolated population. The
equity-first site pair is unchanged (Bni Smih, Bni Mansour); efficient/balanced
sites move. This is why all-located demand is primary (D-015) and
high-confidence is a sensitivity.

### 8.7 School decision layer

At 30 min, **62.6%** of the located HCP 7–12 cohort is covered (official 151-school
network); **13,383** are beyond. At 4 M MAD / 30 min:

| Plan | Gain | Children reached | MAD/child | Equity children newly covered |
|---|---:|---:|---:|---:|
| Efficient | **+3.04 pp** | **1,088** | 3,678 | 0 |
| Balanced | +2.11 pp | 756 | 5,291 | 217 |
| Equity-first | +0.86 pp | 307 | 13,036 | **298** |

Even 6 M MAD efficient leaves roughly **11,900 children** beyond 30 min. The school gap
is comparable to the health gap at a stricter threshold.

### 8.8 How a planner uses it

1. Choose a budget and a policy threshold.
2. Compare the three plans; read the coverage/equity trade-off.
3. Inspect the selected sites and the covered/uncovered map.
4. Check legal land/forest and capacity constraints; flood and protected areas
   are already applied.
5. Treat the sites as **options under a scenario**, not fixed coordinates.
6. Re-run as data, costs or policy change.

---

## 9. Validation and uncertainty register

| Component | What is validated | Result | Residual risk |
|---|---|---|---|
| Access engine | Matrix vs Stage 05 | 0.0024 min median diff | network assumptions, no field |
| Access engine | HCP distance correlation | 0.43 high-confidence | HCP distances are self-reported |
| M1 | Spatial GroupKFold | MAE 13.9, R² 0.58 | long-tail underprediction |
| M1 | 80% interval | 80.0% coverage | wide (45.5 min) |
| M2 health | Spatial CV | AUC 0.934 / AP 0.650 | presence prior, no optimality |
| M2 school | Spatial CV | AUC 0.945 / AP 0.929 | official schools; HCP 7–12 demand; no classrooms |
| R2 | One-factor sensitivity | direction robust | coordinates not robust |
| R2 | High-confidence sensitivity | equity sites unchanged | scale of need understated |
| Regional M1 | Spatial CV | R² 0.038, Spearman 0.34 | screening only |
| Costs | None | 4 M / 2 M MAD assumptions | lumpy portfolio |

**Desk validation only.** No field visits, no interviews, no ground truth for the
selected sites.

---

## 10. Handoff and product interface

The decision layer exports a stable contract in `output/handoff/` (schema
**1.6.0**):

| File | Rows | Content |
|---|---:|---|
| `r1_villages.csv` | 792 (580 located) | access times, M1 interval, EARI/school EARI, confidence |
| `r1_communes.csv` | 27 | coverage, population beyond 60 min, EARI, priority rank |
| `r2_plans.csv` | 27 | health scenarios with `demand_confidence` and `equity_group` |
| `r2_sites.csv` | 54 | selected health sites + constraint audit flags |
| `school_plans.csv` | 27 | primary-school scenarios and school equity group |
| `school_sites.csv` | 54 | selected school sites + constraint audit flags |
| `manifest.json` | — | schema, counts, headline, assumptions, caveats |

The platform layer loads these into PostGIS and serves them through FastAPI
(15 endpoints, GeoJSON for maps, including `/api/v1/school-scenarios`). The
dashboard is the planner-facing layer; it must show confidence, M1 intervals,
`prediction_source`, all three plans and the underlying assumptions.

A separate **backend RAG assistant** (`api/rag_main.py`, port 8001 by default,
tested on 8002) answers planner questions over the same PostGIS tables. It uses
fixed, parameterized SQL tools for every number and a local Ollama model only
for open-ended explanations; it never writes SQL. It exposes JSON and SSE
streaming, comparisons, suggestions and citations. See
[rag-backend.md](rag-backend.md), [rag-api.md](rag-api.md) and
[rag-data-contract.md](rag-data-contract.md). It is read-only and does not
replace the dashboard.

---

## 11. Suggested improvements

### 11.1 Priority table

| Priority | Improvement | Why it matters | Effort | Dependency |
|---|---|---|---|---|
| **P0** | Capacity-aware siting | A facility with 2 staff cannot cover an unlimited population | M | Ministry capacity data or proxies |
| **P0** | Land-tenure / legal forest mask | Flood and protected areas are now applied; legal land/forest is still missing | M | Cadastre / forest service |
| **P0** | Better equity definition — **done** | Adopted vulnerability ∩ EARI; 29 douars / 9,697 people | S | existing data |
| **P0** | Remote expert / directorate review | Desk validation is not enough for a capital plan | S | 3–5 calls |
| **P1** | Uncertainty-aware / robust optimization | Geolocation and travel times are uncertain | M–L | existing intervals |
| **P1** | Localise unlocated douars | 85,688 people have no coordinates | M–L | imagery / local points |
| **P1** | Stronger regional M1 | R² 0.038 outside the pilot is too weak | M–L | more training labels |
| **P1** | M2 backtesting / presence-only methods | Presence model learns history, not optimality | M | facility dates |
| **P2** | Multi-period budgeting and mobile services | One-shot capital plans are unrealistic | L | cost/ops data |
| **P2** | Monitoring and evaluation | Prove the selected sites work | M | implementation data |

### 11.2 Capacity-aware siting

Replace binary coverage with a capacitated model. Each facility has a capacity
`Q(j)` (staff, beds, classrooms). Demand assigned to a site cannot exceed its
capacity:

```
Σ_i population(i) * z(i,j) <= Q(j) * x(j)
y(i) <= Σ_j z(i,j)
```

This turns a coverage model into a realistic allocation model. Until official
capacity data arrives, use type-based proxies and run ±30% sensitivity. The
E2SFCA supply proxies and the relative pressure diagnostic in `capacity.md`
already provide a starting point; they are not a hard constraint.

### 11.3 A better equity definition

The old equity group was the top vulnerability quintile; it was mostly already
covered (81.6%). The adopted group is **vulnerability ∩ EARI** (29 douars /
9,697 people, 29.9% baseline). It preserves the R2 trade-off while targeting a
double-disadvantaged group.

Further options:

- **Access-priority group:** high vulnerability + high EARI (adopted).
- **Composite need index:** standardised access deficit + vulnerability +
  population, with explicit weights.
- **Multiple equity metrics:** bottom-quintile coverage, gap between best and
  worst quintile, and Gini of coverage.

Report the equity group definition in every scenario table. This is a policy
choice, but it should be visible.

### 11.4 Uncertainty-aware optimization

The current optimizer uses point estimates. A robust version would:

1. Sample plausible travel-time matrices (walk speed ±, road closures, M1
   intervals) and demand locations (confidence tiers).
2. Solve the MCLP on each sample.
3. Choose the portfolio that minimises worst-case regret or maximises expected
   coverage (CVaR).

This directly addresses the unlocated douars and the winter
uncertainty. It is more honest than a single deterministic optimum.

### 11.5 Localise the unlocated tier

212 douars / 85,688 people are centroid fallbacks. Options:

- building-footprint clustering on satellite imagery,
- OSM place/fraction matching improvements,
- local focal-point confirmation (phone/video, not field visits),
- confidence-weighted demand in the optimizer.

Even a partial localisation of the 212 unlocated douars would improve both R1 and siting.

### 11.6 M1 improvements

- Train on more provinces once labels exist; the current regional model is an
  extrapolation with R² 0.038.
- Add spatial random effects or a graph neural network over the road network.
- Calibrate intervals by region/commune, not only globally.
- Keep M1 as a gap-filler; never use it to rank the isolated tail.
- Report the strict model alongside the full model to show dependence on OSM.

### 11.7 M2 improvements

- Use presence-only methods (MaxEnt-style, downweighted logistic regression,
  spatial point process) instead of pseudo-absences alone.
- Test pseudo-absence sensitivity.
- Backtest temporally: train on older facilities, test on newer ones.
- Add capacity/attractiveness covariates (staff, beds, classrooms).
- School demand now uses the HCP 7–12 cohort; classroom/teacher capacity is still missing.

### 11.8 Product and validation

- Expose the school endpoints and `prediction_source` in the dashboard (API done).
- EARI is now the R1 priority/display index; R2 uses vulnerability ∩ EARI (see `index-spike.md`).
- Show M1 intervals, confidence, and “why this site” reasons in the dashboard.
- Let planners edit budget, threshold, equity weight and constraints; save and
  compare scenarios.
- Review 20–40 selected sites with the health/education directorates remotely.
- Add a method/data page with all assumptions and attributions.

### 11.9 Engineering

- CI with a PostGIS service so the integration tests run, not skip.
- Schema-version tests for `output/handoff/` (already at 1.6.0).
- Cache the 414k-row matrix; run live solves as background jobs.
- Model registry and deterministic seeds.
- Monitor data drift when HCP/OSM layers are refreshed.

---

## 12. Conclusion

The system is a coherent pipeline, not a collection of models:

- The **GIS engine** provides the measured access times.
- **M1** fills gaps and quantifies uncertainty, but is not truth.
- **R1** turns access into a diagnosis that a planner can read.
- **M2** scores feasible sites, but does not choose.
- **R2** makes the normative choice under explicit budget and equity rules.

The strongest result is the **22.7 pp high-confidence Isolation Gap** and the
explicit **efficiency–equity trade-off**. The weakest parts are the missing
capacity/legal-land constraints, the weak regional M1, and the fact that the
equity group is defined by vulnerability rather than access need.

**What is decision-grade today:** R1 diagnosis, the 60-min prioritisation, and
the R2 scenario comparison, with confidence and assumptions stated.

**What is not decision-grade yet:** construction siting without capacity,
legal land/forest and field checks; regional M1 ranking outside Chefchaouen;
treating the selected coordinates as fixed. The old vulnerability-only equity
group is no longer the primary definition.

**Next three moves:**

1. Add capacity and legal land/forest data.
2. Keep reporting multiple equity metrics; review them with the directorates.
3. Validate the shortlist and wire the school scenarios
   into the dashboard.

---

## Appendix A — Key numbers

| Metric | Value |
|---|---:|
| Region douars / communes / provinces | 3,017 / 146 / 8 |
| Pilot douars / communes / population | 792 total (580 located) / 27 / 349,519 |
| Confidence high / medium / unlocated | 454 / 126 / 212 |
| Facilities regional / health / primary / collège / hospital | 1,502 / 64 / 75 / 48 / 9 |
| Candidate sites / eligible new sites | 511 / 457 |
| Matrix rows / edges / gateways | 296,380 / 375,832 / 172,570 |
| M1 MAE / R² / interval coverage | 13.9 min / 0.58 / 80.0% |
| M2 health AUC / AP | 0.934 / 0.650 |
| M2 school AUC / AP | 0.945 / 0.929 |
| R1 gap all located / high-confidence | 26.1 pp / 22.7 pp |
| People beyond 60 min | 38,534 |
| Children beyond 30 min | 13,383 |
| R2 plans / school plans | 27 / 27 |

## Appendix B — Key files

| File | Content |
|---|---|
| `pipelines/05_access.py` | access engine, E2SFCA, R1 indicators |
| `pipelines/06_features.py` | feature store |
| `pipelines/07_m1.py` | M1 training and intervals |
| `pipelines/08_desk_validation.py` | confidence-aware validation |
| `pipelines/09_sites.py` | candidate sites |
| `pipelines/10_m2_suitability.py` | M2 health model |
| `pipelines/11_optimize.py` | R2 scenarios |
| `pipelines/12_sensitivity.py` | sensitivity and high-confidence case |
| `pipelines/13_handoff.py` | stable handoff |
| `pipelines/14_school_siting.py` | school M2/R2 |
| `src/rifaccess/optimize.py` | MCLP solver |
| `docs/r2-scenarios.md` | R2 results |
| `docs/sensitivity.md` | sensitivity |
| `docs/school-siting.md` | school extension |
| `docs/decisions.md` | decisions D-001…D-024 |
| `api/rag/` | backend RAG service: deterministic tools, hybrid retrieval, LLM, SSE |
| `docs/rag-backend.md` | RAG overview and Phase 2 capabilities |
| `docs/rag-api.md` | RAG API/SSE reference |
| `docs/rag-operations.md` | RAG run, model, data refresh and troubleshooting |
| `docs/rag-evaluation.md` | RAG 32-question evaluation |
| `docs/rag-development.md` | RAG extension guide and safety invariants |
| `docs/rag-data-contract.md` | RAG table/column and scope contract |
| `output/handoff/` | dashboard/API contract |

## Appendix C — Glossary

| Term | Meaning |
|---|---|
| Douar | smallest rural settlement / census unit |
| RAI | Rural Access Index |
| Isolation Gap | classic RAI minus time-based RAI |
| E2SFCA | enhanced two-step floating catchment area |
| MCLP | maximal covering location problem |
| CP-SAT | constraint programming / SAT solver |
| AUC / AP | area under ROC / average precision |
| pp | percentage points |
| Desk validation | validation using existing data, not field visits |
