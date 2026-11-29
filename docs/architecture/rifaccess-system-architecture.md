# RifAccess / SihaMap v3 — System and Architecture

**Design note for the Datathon Data-Territoires 2026**
Pilot region: Tanger-Tétouan-Al Hoceima (TTH, also written TTA), Morocco
Version 3.0 — 18 November 2026
Status: architecture proposal for discussion. This is not an implementation plan.

> This document describes the system we should build, the role of each model, and the decisions that must be settled before writing code. It is deliberately opinionated. Figures that are working assumptions are marked **[ASSUMPTION]**. Sources that still need verification are marked **[VERIFY]**.

> **Update 2026-11-24:** field visits and interviews are not possible in this hackathon. The field-calibration parts of this document are replaced by desk validation; see `../plan/coding-plan.md` and `../desk-validation.md`.

**How to read this document.** Sections 0–2 are the argument; 3–8 are the architecture; 9–13 are the product and the hackathon plan; 14 is the decision list. If you have five minutes, read 0, 1.2 and 7.1.

## Contents

- [0. Read this first](#0-read-this-first) — the system in one page
- [1. Review of the current design](#1-review-of-the-current-design) — what holds up and what does not
- [2. Problem framing](#2-problem-framing) — definitions, service tiers, interventions
- [3. System architecture](#3-system-architecture) — diagrams and output contracts
- [4. Data foundation](#4-data-foundation) — sources, douar geolocation, quality gates
- [5. Access engine](#5-access-engine) — cost surface, two-leg trip, winter, E2SFCA
- [6. M1 — Village access and need model](#6-m1--village-access-and-need-model-r1) — R1
- [7. M2 and the placement optimiser](#7-m2-and-the-placement-optimiser-r2) — R2
- [8. R3 — Mobile convoys](#8-r3--mobile-convoys) — circuits
- [9. Product](#9-product) — personas, screens, trust
- [10. Reference stack](#10-reference-stack) — tools and deployment
- [11. Validation and rigor](#11-validation-and-rigor) — the validation ladder
- [12. Ethics and do-no-harm](#12-ethics-and-do-no-harm)
- [13. Hackathon scope](#13-hackathon-scope) — tiers, roles, demo
- [14. Open decisions](#14-open-decisions)
- Appendices: [A — Formulas](#appendix-a--formulas), [B — Data checklist](#appendix-b--data-checklist), [C — Glossary](#appendix-c--glossary), [D — Sources](#appendix-d--sources)

---

## 0. Read this first

### 0.1 The system in one sentence

RifAccess measures how long each douar in the TTH region really takes to reach a road, a school and a health service in summer and in winter, predicts which douars are isolated and what kind of service they lack, and then optimises where to invest — a facility, a road, a school, a mobile convoy — so that the largest number of people, especially the worst-off, fall within a defensible access threshold for a given budget.

### 0.2 What changes compared with the whiteboard

The whiteboard decomposition is right. The internal framing of the two models needs one important correction.

| Whiteboard | Keep or change | What this document proposes |
|---|---|---|
| Public data + maps | Keep | A documented data foundation with a douar geolocation pipeline |
| One village → M1 → R1 | Keep the position, change the output | R1 is an access diagnosis: times by service, isolation score and flag, need vector, reasons, uncertainty — not only `true/false` and "hospital + school" |
| Multi-village + terrain + weather → M2 → R2 | Keep the position, change the mechanism | M2 scores candidate sites for suitability; a constrained optimiser selects the portfolio. M2 does not output coordinates |
| Build / place / mobile convoy / roads | Keep, but separate | Static siting (R2) and mobile convoys (R3) are different mathematical problems and different products |
| Roles: frontend, backend, design, ML ×2 | Keep | The two ML roles become M1 (access and need) and M2 (site suitability + optimiser) |

**The one-sentence correction:** *do not ask a model to learn the map. Let GIS measure the map, let ML estimate what the map cannot see, and let optimisation choose what to build.*

### 0.3 The three outputs

| Output | Name | Question it answers | Typical form |
|---|---|---|---|
| **R1** | Douar diagnosis | Which douars are isolated, from which service, in which season, and why? | One row per douar: access times, isolation score and flag, need vector, reason codes, confidence |
| **R2** | Investment plan | For a given budget and equity rule, where should we build or upgrade what? | A ranked portfolio of sites and interventions, with coverage gain, cost per person reached, and equity impact |
| **R3** | Mobile service plan | Which douars should a mobile convoy visit, in what order, and how often? | Monthly or seasonal circuits, stops, duration, unmet need |

R1 is the diagnosis. R2 is the decision. R3 is the interim response while R2 is being financed and built.

### 0.4 The five design decisions

1. **The decision is the product, not the model.** A map of isolation is a finding; a budget-constrained portfolio with an equity impact is a decision. Every model must terminate in an action.
2. **GIS is the oracle; ML is the estimator.** The physical access engine is deterministic and auditable. ML is used where data is missing, noisy or incomplete, and to generalise from measured to unmeasured douars. It is not used to invent geography.
3. **Placement is optimisation, not regression.** "Where to build" is a combinatorial problem with hard constraints. A model that outputs latitude and longitude cannot guarantee a budget, a catchment or a maximum travel time.
4. **Equity is an explicit objective, not a slogan.** "Close to all villages equally" is not a well-defined objective. We will define efficiency and equity separately and show the trade-off.
5. **Every number carries a confidence and a reason.** A planner must be able to see why a douar is flagged and how much to trust the result. A bare score is not decision-grade.

### 0.5 Mapping to the existing plan

This document is the **system and architecture** layer. It does not replace `rifaccess-sihamap-combined-plan (1).md`, which remains the project framing, timeline, value proposition and delivery plan. The relationship is:

| Existing plan | This document |
|---|---|
| Layers A (access), B (health), C (decision) | Sections 5, 6, 7 and 8 |
| Indicators (RAI-T, HAI, Isolation Gap, Priority Score) | Section 2 and Appendix A |
| Tier 1 / 2 / 3 scope | Section 13 |
| Data table | Section 4 and Appendix B |
| Week-by-week plan and roles | Section 13 |

---

## 1. Review of the current design

### 1.1 What is strong

- **The decomposition is correct.** Diagnose one village, aggregate many villages, then decide at the regional level. That mirrors how a health or education directorate actually works: it needs both a local diagnosis and a provincial investment case.
- **The region is the right choice.** TTH combines high mountains, dispersed habitat, seasonal snow, a long rural road network and a real data ecosystem (HCP douar tables, OSM, Copernicus DEM, WorldPop). It is difficult enough to be interesting and small enough to finish.
- **The two-stage story is demo-friendly.** A jury can follow "this douar is isolated → these ten douars together justify a health centre here". That is much stronger than a single map.
- **The intervention comparison is the real differentiator.** Comparing a road, a school, a clinic and a mobile convoy on the same budget scale is more original than any individual model. It should be the centre of the pitch, not an afterthought.
- **The data assets exist.** The HCP RGPH 2024 douar table is a rare asset: ~3,020 douars with population and household structure. Very few hackathon teams will have that.
- **The existing plan already contains the right instincts**: time-based access, winter scenarios, the Isolation Gap, honest limitations. This document tries to preserve those instincts while fixing the model framing.

### 1.2 What does not hold up

The whiteboard says: *one village → M1 → isolation true/false + recommendation of hospital and school → R1; multiple villages + terrain + weather → M2 → where to build → R2.* That is a good system sketch. It is not yet a trainable or defensible ML design. Eight issues need to be fixed.

| # | Issue in the current framing | Why it matters | What to do instead |
|---|---|---|---|
| 1 | **M1 outputs `isolated = true/false` as a learned label** | There is no ground truth for "isolated". If the label is a threshold on travel time, then it is a definition, not a learning target. Training a classifier on it teaches the model to reproduce a rule, and evaluating it against the same rule is circular | Define isolation with a transparent index. Use ML to estimate access where data is missing, to calibrate the index against field observations, and to predict need. Report a calibrated probability, not a fake certainty |
| 2 | **M1 recommends "hospital + school" per village** | A douar of 300–800 people is not the planning unit for a hospital. Hospitals serve tens of thousands of people and are planned at provincial level. A school is not one thing either: primary, collège, lycée, boarding, transport | Output a **need vector by service tier**: primary school, collège, health centre/dispensaire, hospital referral, mobile convoy, road upgrade. Each tier has its own catchment, threshold and cost |
| 3 | **M2 outputs where to build** | Placement is a combinatorial problem with hard constraints: budget, slope, flood risk, land, catchment population, capacity, maximum travel time. A regression or a neural network that outputs coordinates cannot guarantee any of them, and there are no labels of "optimal location" to learn from | M2 becomes a **site suitability model** (where is it feasible and plausible to build?). A separate **constrained optimiser** (MCLP, p-median, capacitated facility location) selects the portfolio |
| 4 | **"Close to all villages equally"** | Equal distance is geometrically impossible and politically undesirable. A site cannot be equally close to villages on both sides of a ridge. "Equal" also hides the difference between efficiency (total people reached) and equity (the worst-off are reached) | Define the objective explicitly: maximise population-weighted coverage within a threshold, or minimise population-weighted travel time. Add equity constraints (max time, coverage of the bottom quintile) and show the Pareto frontier |
| 5 | **A universal "less than 2 hours walking" rule** | In the Rif, 2 hours of walking is roughly 4–6 km and 400–800 m of climb. Requiring every douar to be within 2 hours' walk of a hospital would imply dozens of hospitals and is not affordable. A single threshold for all services also confuses walking with motorised access | Use **tiered thresholds by service and mode** (e.g. 30 min walk to primary school, 60 min to a health centre, 90–120 min by road to a hospital). Treat them as adjustable policy parameters, and show the cost of tightening them |
| 6 | **Running M1 independently for every village, then repeating it 3,020 times** | Per-village inference loses spatial context (neighbouring douars, shared roads, shared facilities) and is computationally wasteful if each run does its own routing. The whiteboard's "multi-village" step is exactly where the useful signal is | Build one **multi-source accessibility surface** for the whole region (a handful of raster passes), then a per-douar feature table. M1 sees the douar *and* its spatial neighbourhood. No per-village Dijkstra |
| 7 | **Using the HCP douar table as if it had coordinates** | The HCP douar file has population and households but **no coordinates** (confirmed in `../data.md`). Every map, every travel time and every recommendation depends on locating those 3,017 douars | Treat douar geolocation as an explicit sub-project with confidence tiers, multiple methods and field validation. Show unlocated douars separately on the map |
| 8 | **Putting mobile convoys inside R2** | A convoy is not a building. It is a periodic routing and scheduling problem: who to visit, in what order, with what capacity, how often. It also depends on real-time or seasonal need data that we do not have | Make it **R3**, a separate module. Be honest that it recommends *priority circuits*, not real-time dispatch. "Who is in need" becomes a transparent need proxy, not a claim of live knowledge |

### 1.3 The corrected mental model

```
        MEASURE                 PREDICT                  PLACE                    MOVE
   ┌──────────────┐       ┌──────────────┐       ┌──────────────────┐      ┌──────────────┐
   │ GIS access   │       │ M1: village  │       │ M2: suitability  │      │ R3: convoy   │
   │ engine       │  ───► │ access/need  │  ───► │ + OR optimiser   │ ───► │ routing      │
   │ (determin.)  │       │ (statistical)│       │ (combinatorial)  │      │ (scheduling) │
   └──────────────┘       └──────────────┘       └──────────────────┘      └──────────────┘
          │                      │                       │                       │
          ▼                      ▼                       ▼                       ▼
     access surfaces         R1 diagnosis            R2 investment plan       R3 circuits
     travel times            isolation + need        sites + budget           stops + frequency
```

**The governing principle:** use the cheapest tool that can answer the question.

- If the question is physical ("how long does it take to walk from here to the road?"), use **GIS**, not ML.
- If the question is estimation under missing or noisy data ("what is the likely access time in an unmapped douar?"), use **ML**.
- If the question is a constrained choice ("which five sites maximise coverage under a budget?"), use **optimisation**, not ML.
- If the question is normative ("what counts as isolated?"), use a **transparent rule** that a policymaker can change.

### 1.4 Division of labour

| Question | Tool | Why this tool |
|---|---|---|
| How long to walk from this douar to a road? | Cost surface + anisotropic least-cost path | Physical, deterministic, auditable |
| How long to drive from the road to a hospital? | Road graph routing | Network topology matters |
| Is this douar isolated? | Transparent index + M1 calibration | The definition must be political, the estimate can be statistical |
| Which service is missing? | Gap analysis by tier + demand model | A hospital and a primary school are not substitutes |
| Where can we build? | M2 site suitability | Learns feasibility patterns from terrain, land cover, roads and existing facilities |
| Which sites should we choose? | MCLP / p-median / CFLP | Hard constraints, combinatorial choice |
| Which douars should a convoy visit? | Prize-collecting VRP / orienteering | Routing and scheduling, not siting |
| Why this recommendation? | SHAP + reason codes + sensitivity | Trust and accountability |

---

## 2. Problem framing

### 2.1 Territory and units

| Unit | Definition | Count in TTH | Role in the system |
|---|---|---|---|
| **Region** | Tanger-Tétouan-Al Hoceima | 1 (≈4.03 M people, ≈16,157 km²) | Reporting and regional budget |
| **Province** | Administrative subdivision | 8 | Health and education planning, hospital catchment |
| **Commune** | Rural or urban commune | 146 | Local investment, aggregation, political decision |
| **Douar** | Smallest rural settlement unit in the HCP census | ≈3,020 | Unit of diagnosis and access measurement |

Two properties of the douar matter and are often forgotten:

- **Grouped vs dispersed.** A dispersed douar may have the same population as a grouped one but a much larger footprint. Serving it with a school or a clinic is a different problem. The HCP douar table has a `type de douar` field; it must be a feature.
- **Name ambiguity.** Douar names repeat across communes, and Arabic/French transliterations vary. Geolocation cannot rely on names alone.

### 2.2 Definitions

| Term | Working definition | Where it is computed |
|---|---|---|
| **Access time** | Door-to-door travel time from the douar centroid to the service, by the assumed mode and season | Access engine (Section 5) |
| **Isolation** | A state in which access time to one or more essential services exceeds a policy threshold, weighted by population vulnerability | Isolation index (Section 2.4) + M1 |
| **Need** | The gap between demand and available capacity, normalised by the normative threshold | Gap analysis + M1 |
| **Coverage** | Share of population within the threshold of a service | Aggregation |
| **Equity** | How access is distributed across places and groups; measured by the gap between the worst-off and the median, the Gini coefficient, and coverage of vulnerable groups | Evaluation (Section 11) |
| **Intervention** | A discrete action with a cost and an effect on access: build a facility, upgrade a road, add a convoy, add school transport or boarding | R2 / R3 |
| **Isolation Gap** | The difference between a classic distance-based indicator and a time-based indicator. It shows what the classic measure hides | Headline indicator |

### 2.3 Service tiers and proposed thresholds

These are **proposed defaults**, not official Moroccan standards. They must be validated with the regional health and education directorates before they are used to rank investments.

| Tier | Service | Typical catchment | Proposed summer threshold | Winter adjustment **[ASSUMPTION]** | Intervention options |
|---|---|---|---|---|---|
| S1 | Primary school | 1–3 km | 30 min walk | +30–50% | Build or extend school, school transport, boarding |
| S2 | Collège | 5–10 km | 45–60 min | +40–60% | Build collège, Dar Taliba/boarding, transport |
| S3 | Health centre / dispensaire | 5–15 km | 60 min | +40–70% | Build or upgrade centre, mobile unit, telemedicine |
| S4 | Hospital | 30–60 km | 90–120 min by road | +30–50% | Hospital, ambulance, referral, road upgrade |
| S5 | All-season road access | — | 30 min walk to a drivable road | +50–100% | Track upgrade, bridge, culvert |

Why these thresholds are not arbitrary:

- **Primary school at 30 minutes** reflects the age of the children and the daily frequency of the trip. A 6-year-old cannot walk 90 minutes each way.
- **Health centre at 60 minutes** is in the range of the WHO/UNICEF primary health care access norm (about one hour; the exact norm varies by programme).
- **Hospital at 90–120 minutes by road** reflects the fact that hospital care is motorised and episodic. A walking threshold would be meaningless for a provincial hospital.
- **Road access at 30 minutes** is the upstream constraint. If a douar cannot reach a drivable road, every motorised service is worse than the model says.

> **Policy parameter, not universal truth.** The dashboard must let the planner change each threshold and see the cost. "What does it cost to bring every douar within 60 minutes of a health centre instead of 90?" is a more useful question than a fixed rule.

### 2.4 What "isolated" means

A bare boolean is not decision-grade, but planners do need a flag. The system should produce three things:

1. **An access vector** — travel time to each service tier, by season.
2. **An isolation score** (0–100) — a transparent, weighted measure of how far the douar is beyond the thresholds, multiplied by vulnerability.
3. **A flag and reasons** — a policy flag when the score or a critical service exceeds a threshold, accompanied by human-readable reason codes.

A working specification:

```
d(i,s) = clip( (T(i,s) - τ(s)) / τ(s), 0, 1 )          access deficit for douar i, service s
I(i)   = 100 * ( Σ_s w(s) * d(i,s) ) * (1 + β*v(i)) / (1 + β)
```

where `T(i,s)` is the access time, `τ(s)` the threshold, `w(s)` the service weight (Σw = 1), `v(i)` the vulnerability percentile (0–1) and `β` the vulnerability amplification factor (proposed 0.5). The deficit is capped at 1 so that a single extreme service does not dominate the score; the raw access time is always reported alongside it. The example above uses equal service weights for illustration; the real weights are a policy choice and must be validated.

| Component | Example |
|---|---|
| `I(i)` | 72 / 100 |
| Flag | `isolated = true` because health centre > 60 min **and** hospital > 120 min |
| Reasons | `walk_to_road = 60 min`, `health_centre = 110 min`, `hospital = 220 min`, `no_paved_road_within_4.2 km`, `share_over_60 = 0.31` |
| Confidence | `medium` (douar location confidence: 0.78; OSM road completeness: medium) |

**Why this is better than a learned boolean:**

- The definition is visible and can be challenged by a policymaker.
- The score can be decomposed into reasons, which is what a planner needs.
- M1 can still learn to estimate the score and its uncertainty where the GIS data is incomplete, but it cannot silently redefine isolation.
- The flag is a policy decision, not a model output. That is the correct separation of powers.

### 2.5 The intervention menu

The "recommendation of buildings" becomes a menu of interventions. Each has a different effect mechanism, cost structure and data requirement.

| Intervention | Effect mechanism | Cost structure **[ASSUMPTION]** | Data needed | Output |
|---|---|---|---|---|
| New or extended primary school | Reduces S1 time | Capex + teachers | Candidate site, school-age population, land | R2 |
| New collège | Reduces S2 time | Capex + teachers + boarding | Candidate site, pupils, transport | R2 |
| New health centre / dispensaire | Reduces S3 time and adds capacity | Capex + staff + equipment | Candidate site, demand, staffing norm | R2 |
| Hospital | Reduces S4 time | Large capex, provincial decision | Province plan, catchment, referrals | R2 (rare) |
| Mobile convoy | Periodic S3 coverage | Opex per circuit (vehicle, staff, fuel) | Roads, vehicle capacity, schedule | R3 |
| Road / track upgrade | Reduces S1–S5 time | Cost per km, terrain-dependent | Road segment, slope, structures | R2 |
| School transport | Reduces S1–S2 time | Opex per route | Roads, pupils, vehicle | R3-like |
| Boarding (Dar Taliba) | Removes daily travel for secondary pupils | Opex per student | School capacity, demand | R2 / R3 |
| Telemedicine / connectivity | Improves quality and triage, not physical access | Equipment + connectivity | Mobile coverage | Optional layer |

The menu matters because it changes the optimisation. A road upgrade changes the **cost surface** for many douars at once. A school changes the **coverage** of one service. A convoy changes **who is visited this month**. They cannot be compared on a single "buildings" axis.

### 2.6 Questions the system must answer

| # | Question | Output | Primary method |
|---|---|---|---|
| Q1 | Which douars are beyond 30/60/90/120 minutes from each service, in summer and winter? | R1 | Access engine |
| Q2 | How many people does the classic distance indicator classify as accessible, and how many does the time-based measure classify as isolated? | R1 + headline | Isolation Gap |
| Q3 | Which douars combine isolation, vulnerability and service deficit? | R1 ranking | Composite index |
| Q4 | For a given budget, which mix of facilities, roads, schools and convoys reaches the most people, and with what equity impact? | R2 | M2 + MCLP/p-median |
| Q5 | Which douars should a mobile convoy visit, in what order, and how often? | R3 | VRP / orienteering |
| Q6 | How sensitive is the answer to the thresholds, the winter factors and the douar locations? | Sensitivity report | Scenario runs |

---

## 3. System architecture

### 3.1 Context

```mermaid
flowchart LR
  subgraph SOURCES["Open and field data"]
    HCP["HCP RGPH 2024"]
    OSM["OSM / Overture"]
    EO["DEM, land cover, climate"]
    MIN["Ministry facility lists"]
    FIELD["Field validation"]
  end

  subgraph PLATFORM["RifAccess platform"]
    MODELS["Access engine<br/>M1 + M2 + optimiser"]
    API["Scenario API"]
    UI["Decision dashboard"]
  end

  subgraph ACTORS["Decision makers"]
    RC["Regional council"]
    HD["Health directorate"]
    ED["Education directorate"]
    CM["Communes"]
    NG["NGOs and partners"]
  end

  HCP --> MODELS
  OSM --> MODELS
  EO --> MODELS
  MIN --> MODELS
  FIELD --> MODELS
  MODELS --> API
  API --> UI
  UI --> RC
  UI --> HD
  UI --> ED
  UI --> CM
  UI --> NG
  RC --> DECISIONS["Budget, siting and convoy decisions"]
  HD --> DECISIONS
  ED --> DECISIONS
  CM --> DECISIONS
  NG --> DECISIONS
```

### 3.2 The four loops

```mermaid
flowchart LR
  M["1. MEASURE<br/>GIS access engine"] --> P["2. PREDICT<br/>M1 village model"]
  P --> R1["R1<br/>douar diagnosis"]
  R1 --> O["3. PLACE<br/>M2 suitability + OR"]
  O --> R2["R2<br/>investment plan"]
  R2 --> V["4. MOVE<br/>convoy routing"]
  V --> R3["R3<br/>convoy circuits"]
  R3 -. feedback .-> M
```

The loop is deliberate. R2 is not the end of the story: a convoy is an interim response, and its results (which douars were visited, what was observed) should feed back into the next diagnosis. In a hackathon, this feedback can be a designed feature rather than a live integration.

### 3.3 Containers

```mermaid
flowchart TB
  subgraph CLIENT["Client"]
    WEB["Next.js + MapLibre GL<br/>dashboard and scenario UI"]
  end

  subgraph SERVE["Serving"]
    API["FastAPI<br/>scenario and data API"]
    CACHE["Redis / CDN cache"]
    TILES["PMTiles + COG<br/>map and raster tiles"]
  end

  subgraph COMPUTE["Analytics"]
    GIS["Access engine<br/>GRASS GIS + GDAL + OSMnx"]
    ML["M1 + M2<br/>LightGBM + SHAP"]
    OR["Optimiser<br/>OR-Tools CP-SAT / routing"]
  end

  subgraph DATA["Data"]
    PG["PostGIS<br/>vector and results"]
    PQ["Parquet<br/>per-douar feature store"]
    OBJ["Object storage<br/>raster, tiles, reports"]
  end

  WEB --> API
  WEB --> TILES
  API --> CACHE
  API --> PG
  API --> OR
  API --> ML
  GIS --> PG
  GIS --> PQ
  GIS --> OBJ
  ML --> PQ
  OR --> PG
  PQ --> ML
  PG --> OR
```

> **Implementation note (RAG assistant).** A separate read-only service,
> `api/rag_main.py`, answers planner questions over the same PostGIS database
> and a local Ollama model. It uses fixed, parameterized SQL tools for every
> number and the LLM only for open-ended explanations; it never writes to the
> database and does not replace the scenario API or dashboard. It exposes JSON
> and SSE streaming, comparisons, suggestions and citations. See
> [../rag-backend.md](../rag-backend.md) and [../rag-api.md](../rag-api.md).

### 3.4 End-to-end pipeline

```mermaid
flowchart LR
  A["Raw data<br/>HCP, OSM, DEM,<br/>ministries, climate"] --> B["Harmonise<br/>CRS, codes, dedupe"]
  B --> C["Locate douars<br/>confidence tiers"]
  B --> D["Build road graph<br/>and gateways"]
  B --> E["Build cost surface<br/>summer / winter"]

  C --> F["Per-douar features"]
  D --> G["Two-leg access times"]
  E --> G
  G --> H["M1<br/>isolation, need,<br/>uncertainty"]
  F --> H
  H --> I["R1<br/>douar diagnosis"]

  H --> J["M2<br/>site suitability"]
  B --> J
  J --> K["Candidate sites"]
  K --> L["OR<br/>MCLP / p-median<br/>budget and equity"]
  L --> M["R2<br/>investment plan"]

  M --> N["R3<br/>convoy routing"]
  M --> O["Dashboard + report"]
  I --> O
  N --> O
```

### 3.5 Output contracts

These are conceptual JSON contracts. They are deliberately explicit: the contract is what the frontend, the report and the jury see, so it must carry uncertainty and reasons, not only a score.

**R1 — one douar**

```json
{
  "douar_id": "TTH-CHE-0142",
  "name": "Douar example",
  "commune": "Commune example",
  "province": "Chefchaouen",
  "location": {"lat": 35.12, "lon": -5.04, "confidence": 0.82, "method": "osm_match"},
  "population": 640,
  "households": 112,
  "vulnerability": {"score": 0.50, "share_over_60": 0.17, "share_under_15": 0.31, "illiteracy": 0.44},
  "access": {
    "road": {"summer_min": 60, "winter_moderate_min": 85, "winter_severe_min": 110},
    "primary_school": {"summer_min": 55, "winter_moderate_min": 70},
    "college": {"summer_min": 110, "winter_moderate_min": 140},
    "health_centre": {"summer_min": 110, "winter_moderate_min": 145},
    "hospital": {"summer_min": 220, "winter_moderate_min": 260}
  },
  "isolation": {
    "score": 72,
    "flag": true,
    "critical_services": ["health_centre", "hospital"],
    "reasons": [
      "walk_to_road_60_min",
      "health_centre_over_threshold_by_50_min",
      "no_paved_road_within_4.2_km"
    ]
  },
  "need": [
    {"service": "health_centre", "gap": 0.50, "priority": "high", "intervention": "mobile_convoy_or_new_centre"},
    {"service": "college", "gap": 0.50, "priority": "medium", "intervention": "school_transport_or_boarding"}
  ],
  "uncertainty": {"access_time_mae_min": 11, "location_confidence": 0.82, "data_quality": "medium"}
}
```

**R2 — one investment plan**

```json
{
  "scenario_id": "CHE-2027-B8M",
  "budget_mad": 8000000,
  "objective": "maximise_weighted_coverage",
  "constraints": {"max_time_health_centre_min": 90, "min_coverage_bottom_quintile": 0.75},
  "sites": [
    {
      "site_id": "S-017",
      "facility_type": "health_centre",
      "lat": 35.08,
      "lon": -5.11,
      "suitability": 0.81,
      "catchment_population": 12400,
      "coverage_gain": 3100,
      "cost_mad": 4200000,
      "cost_per_person_reached": 1355,
      "equity_impact": {"bottom_quintile_gain": 0.18, "max_time_reduction_min": 37}
    }
  ],
  "metrics": {
    "coverage_before": 0.58,
    "coverage_after": 0.71,
    "mean_time_before_min": 64,
    "mean_time_after_min": 49,
    "gini_before": 0.31,
    "gini_after": 0.24
  },
  "pareto": [
    {"plan_id": "efficient", "coverage": 0.74, "equity_gap": 0.22, "cost_mad": 8000000},
    {"plan_id": "balanced", "coverage": 0.71, "equity_gap": 0.14, "cost_mad": 8000000},
    {"plan_id": "equity_first", "coverage": 0.66, "equity_gap": 0.08, "cost_mad": 8000000}
  ],
  "explanation": {
    "why_this_site": ["flat enough to build", "within 45 min of 9 douars", "near existing road and water"],
    "trade_off": "This plan gives up 3 coverage points to reduce the worst-off gap by 8 points."
  }
}
```

**R3 — one convoy circuit**

```json
{
  "circuit_id": "CHE-CONVOY-2027-03",
  "period": "2027-03",
  "vehicle": {"type": "4x4 medical unit", "capacity_consultations": 120, "max_duration_h": 8},
  "stops": [
    {"douar_id": "TTH-CHE-0142", "arrival": "09:10", "service_min": 90, "priority_score": 0.86},
    {"douar_id": "TTH-CHE-0157", "arrival": "11:20", "service_min": 75, "priority_score": 0.79}
  ],
  "coverage": {"villages_served": 7, "population_reached": 2840, "consultations_estimated": 112},
  "unmet": [{"douar_id": "TTH-CHE-0201", "reason": "road impassable in winter"}],
  "limits": "Planning estimate only. No real-time patient data."
}
```

---

## 4. Data foundation

### 4.1 Source inventory

The table below separates what is **confirmed** (accessed or verified in `../data.md` or during this review), what is **likely** (well-known public dataset, coverage not yet checked for TTH) and what is **to verify** (needs a download or a phone call).

| Theme | Source | Use in the system | Grain / format | Status | Notes |
|---|---|---|---|---|---|
| **Administrative boundaries** | OSM `admin_level=8` via Geofabrik | Commune aggregation, maps | Polygon, 146 communes | Confirmed in `../data.md` | No HCP code; 140/146 name matches, 6 to fix |
| | GADM 4.1 level 4 | Fallback | Polygon | Confirmed | Outdated 16-region split; do not use as primary |
| | HDX COD-AB Morocco | Province and region | Polygon | Confirmed | Region/province only |
| **Douar population** | HCP RGPH 2024 douar table | Demand, vulnerability, diagnosis | ~3,020 rows, XLSX | Confirmed in `../data.md` | **No coordinates**; this is the central geolocation problem |
| **Commune indicators** | HCP RGPH 2024 XLSX + Superset API | Vulnerability, validation | Commune | Confirmed in `../data.md` | The Superset platform adds distance to paved road; excellent external check |
| **Buildings and settlements** | Overture Maps buildings | Douar geolocation, building density | Global, GeoParquet | Likely | Combines OSM, Google and Microsoft; check TTH coverage |
| | Microsoft GlobalMLBuildingFootprints | Same | Global, GeoJSON/Parquet | Likely | ODbL; available on Planetary Computer |
| | World Settlement Footprint 2019 | Settlement cluster detection | 10 m binary mask | Likely | Sentinel-1/2 derived; global |
| | GHSL built-up / GHS-POP | Settlement and population | 100 m / 1 km | Likely | Useful cross-check |
| | Google Open Buildings | — | — | **Not usable** | Does not cover TTH per `../data.md` (0 tiles) |
| **Population grids** | WorldPop R2025A 100 m | Disaggregation, cross-check | 100 m GeoTIFF | Confirmed in `../data.md` | Choose one grid and document it |
| | Kontur Population | Alternative | 400 m hex, GeoPackage | Confirmed in `../data.md` | Good for sparse rural areas |
| **Roads and tracks** | OSM Morocco (Geofabrik) | Network, drivable road, gateways | PBF, daily | Confirmed in `../data.md` | Completeness varies; unmapped tracks are the main bias |
| | Overture transportation | Cross-check | Global | Likely | May fill some OSM gaps |
| **Terrain** | Copernicus DEM GLO-30 | Slope, cost surface | 30 m COG tiles | Confirmed in `../data.md` | Prefer AWS tiles |
| | SRTM / ALOS AW3D30 | Fallback / cross-check | 30 m | Likely | Useful for void filling |
| **Land cover** | ESA WorldCover 10 m | Walking friction, site suitability | 10 m, 2020/2021 | Likely | Global, CC BY 4.0 |
| | Dynamic World | Near-real-time land cover | 10 m | Likely | Optional |
| **Rivers and water** | HydroSHEDS | Streams, crossing penalties | Vector/raster | Likely | Good for terrain barriers |
| | OSM waterways | Local detail | Vector | Likely | Incomplete in remote areas |
| **Rainfall** | CHIRPS | Winter scenario, erosion | 5 km daily | Likely | Use climatology, not a single year |
| **Climate** | ERA5-Land | Temperature, snow, heat | 9 km hourly | Likely | Optional; heavy |
| | NASA POWER | Daily climate | Point/grid | Likely | Easier for a hackathon |
| **Snow** | MODIS MOD10A2 | Winter snow barriers | 500 m, 8-day | To verify | Cloud gaps; combine with elevation |
| **Flood** | JRC Global Flood Hazard | Site feasibility | Global raster | To verify | Check resolution for small Rif valleys |
| **Protected areas** | WDPA | Site constraints | Global polygon | To verify | Important in the Rif parks |
| **Schools** | MENPS `data.gov.ma` lists (primary, collégial, qualifiant, July 2026) | Destinations, capacity proxies | Commune-level XLSX | Confirmed | Lists have names and communes; coordinates are not guaranteed |
| | OSM / HOT education facilities (HDX) | Point locations | Vector | Confirmed | Incomplete but georeferenced |
| | Giga school mapping | Cross-check / missing coordinates | Global | To verify | Morocco coverage not confirmed |
| **Health facilities** | MSPS `data.gov.ma` hospital list 2025 | Hospitals | Province/region XLSX | Confirmed | Names and categories; coordinates not guaranteed |
| | MSPS ESSP 2025 | Primary health establishments | Commune/category XLSX | Confirmed | Good for facility type and counts |
| | healthsites.io / HOT health facilities (HDX) | Point locations | Vector | Confirmed | Community-validated; cross-check |
| **Facility capacity** | Ministry "Santé en chiffres", provincial stats | E2SFCA supply | Province/type | To verify | If unavailable, use type-based proxies |
| **School enrolment** | RGPH 2024 scolarisation; MENPS stats | Validation and demand | Commune | Confirmed | A low enrolment rate in a high-barrier commune is corroborating evidence |
| **Vulnerability** | RGPH 2024 (illiteracy, disability, housing, water, age) | Weighting | Commune, douar where available | Confirmed | Prefer RGPH over old communal HDI |
| **Road distance check** | RGPH platform "distance moyenne des logements à la route goudronnée" | External validation | Commune | Confirmed in `../data.md` | A rare independent check on our road distances |
| **Connectivity** | Ookla Open Data | Optional connectivity layer | Global, quarterly | Confirmed in `../data.md` | **CC BY-NC-SA: non-commercial**; check before business use |
| | OpenCellID | Cell tower locations | Global | Confirmed in `../data.md` | Free token required |
| **Field validation** | Teachers, health workers, associations, drivers | Calibration and truth | 20–40 douars | To do | The most valuable data we do not yet have |

### 4.2 The douar geolocation problem

This is the highest-risk part of the project. The HCP douar table gives population and household structure but no coordinates. If the 3,020 douars are placed badly, every travel time, every map and every recommendation is wrong. It deserves its own workstream, not a preprocessing footnote.

**Methods, in order of confidence:**

1. **Name matching to OSM places.** Match the douar name (Arabic, French, transliteration variants) to OSM `place=hamlet/village` nodes within the correct commune. Use `name`, `name:ar`, `name:fr`, `alt_name`, `old_name`. Score by string similarity, distance to commune centroid and population plausibility.
2. **Settlement cluster detection.** Use WSF 2019, GHSL or Overture buildings to detect built-up clusters. Build connected components, compute centroids and built-up area. Assign douar names to clusters using name similarity and population. This is the fallback when OSM has no place node.
3. **HCP commune constraint.** A douar must fall inside its commune polygon. Use this to reject impossible matches and to rank candidates.
4. **Manual review.** For ambiguous cases, inspect satellite imagery and OSM in QGIS. Record the decision and the evidence.
5. **Field check.** For a sample of 20–40 douars, ask a teacher, a health worker or a local association to confirm the location. Use this to estimate the error rate of each method.

```mermaid
flowchart TB
  A["HCP douar table<br/>name, commune, population"] --> B["Match to OSM places<br/>name + variants + commune"]
  A --> C["Detect settlement clusters<br/>WSF / GHSL / Overture"]
  B --> D{"Confident match?"}
  C --> D
  D -- yes --> E["Point + high confidence"]
  D -- no --> F["Candidate clusters<br/>inside the commune"]
  F --> G["Score: name similarity,<br/>population, distance,<br/>built-up area"]
  G --> H{"Score above threshold?"}
  H -- yes --> I["Point + medium confidence"]
  H -- no --> J["Manual review<br/>QGIS + satellite imagery"]
  J --> K["Point + low confidence<br/>or unresolved"]
  E --> L["Douar point layer<br/>with method and confidence"]
  I --> L
  K --> L
```

**Confidence tiers:**

| Tier | Meaning | Use in the product |
|---|---|---|
| **High** | Exact or near-exact OSM match, inside the commune, population plausible | Full ranking and mapping |
| **Medium** | Settlement cluster match or fuzzy name match with a plausible population | Ranking with a visible caveat; sensitivity analysis |
| **Low** | Manual placement, ambiguous name, or unresolved | Shown as a hollow point; excluded from headline claims; flagged for field check |

**Why this matters for the jury:** a map that shows 3,020 douars with a confidence layer is more credible than a map that pretends every point is exact. The confidence layer is a feature, not an admission of weakness.

### 4.3 Facility entity resolution

The official lists and OSM do not share identifiers. A school may appear in the MENPS list, in OSM, and in a Giga extract with three different names. The system needs one facility table with a confidence score.

**Process:**

1. **Normalise names** — Arabic/French transliteration, remove diacritics, standardise "Centre", "École", "مدرسة", etc.
2. **Block by commune and type** — only compare facilities of the same type in the same commune.
3. **Match** — exact name, fuzzy name (token set ratio), address tokens, distance.
4. **Geocode** — if the official list has no coordinates, use the commune centroid, the nearest OSM facility of the same type, or a building cluster. Mark the method.
5. **Deduplicate** — one row per physical facility, with source links.
6. **Manual review** — the 50–100 most important facilities (hospitals, large health centres, collèges) deserve a human check.

**Output schema (conceptual):**

| Field | Example | Notes |
|---|---|---|
| `facility_id` | `MA-TTH-CHE-HC-0031` | Stable internal ID |
| `type` | `health_centre` | Controlled vocabulary |
| `name` | `Centre de Santé ...` | Normalised |
| `commune_code` | `...` | From the crosswalk |
| `geom` | `POINT(...)` | With `location_method` and `confidence` |
| `capacity` | `staff=6; beds=0` | Or a type-based proxy |
| `sources` | `MENPS-2026; OSM; healthsites` | Provenance |
| `status` | `open`, `planned`, `unknown` | Do not route to a closed facility |

### 4.4 Feature store

One row per douar. This is the table M1 sees. It must be reproducible and versioned.

| Group | Examples | Source |
|---|---|---|
| **Identity** | douar ID, name, commune, province, type (grouped/dispersed) | HCP |
| **Population** | population, households, share <15, share >60, share female | HCP |
| **Vulnerability** | illiteracy, disability, housing quality, water, electricity, poverty proxy | HCP RGPH |
| **Terrain** | mean elevation, mean slope, max slope, terrain ruggedness index, share slope >15% | Copernicus DEM |
| **Land cover** | share built-up, agriculture, forest, bare, water; land cover diversity | ESA WorldCover |
| **Hydro** | distance to river, stream density, crossing count on least-cost path | HydroSHEDS / OSM |
| **Roads** | distance to nearest road, road density in 5 km, share of unpaved roads, nearest road class | OSM |
| **Access** | walk time to road, drive time to each service, E2SFCA score, winter penalty | Access engine |
| **Facilities** | nearest facility by type, facility capacity, competition (facilities within 10 km) | Facility table |
| **Climate** | annual rainfall, rainy days, snow days, heat days | CHIRPS / ERA5-Land / MODIS |
| **Spatial context** | population in 5/10/15 km, mean isolation of neighbouring douars, distance to commune centre | Computed |
| **Confidence** | douar location confidence, OSM completeness score, facility match confidence | Computed |

**Spatial context is not optional.** A douar's isolation depends on its neighbours and on shared infrastructure. Features such as "population within 10 km", "mean access time of the 10 nearest douars" and "distance to the nearest paved road segment" give M1 the context that a per-village model would miss.

### 4.5 Data quality gates

Run these before any model. If a gate fails, stop and fix the data; do not train on it.

- [ ] Every douar falls inside its commune polygon (or is explicitly flagged as an exception).
- [ ] The sum of douar populations matches the RGPH commune total within ±1% (or the discrepancy is documented).
- [ ] Every facility type is in the controlled vocabulary; no free-text types reach the model.
- [ ] The road graph is connected; every douar snaps to a road within a documented maximum distance.
- [ ] The cost surface has no nodata holes inside the region.
- [ ] Winter access time ≥ summer access time for every douar and service.
- [ ] Every access time is positive and below a documented maximum (e.g. 24 h).
- [ ] Every result carries a confidence or uncertainty field.
- [ ] Every map layer has a source, date and license in the metadata table.
- [ ] A random sample of 30 douars has been visually checked on satellite imagery.

---

## 5. Access engine

The access engine is the foundation of everything else. It is deterministic, reproducible and independent of the ML models. If the access engine is wrong, no model can save the result.

### 5.1 Cost surface

**Inputs:** Copernicus GLO-30 DEM, ESA WorldCover, OSM roads/tracks, HydroSHEDS rivers, rainfall and snow proxies.

**Steps:**

1. **Slope.** Compute slope from the DEM in metres per metre (rise/run), not degrees, because Tobler's function uses the tangent.
2. **Walking speed.** Apply Tobler's hiking function:

```
W(S) = 6 * exp(-3.5 * |S + 0.05|)        [km/h]
S = Δh / Δx                              [rise / run]
```

At flat ground, `W ≈ 5.0 km/h`; at a 20% uphill slope, `W ≈ 2.5 km/h`; at 30%, `W ≈ 1.8 km/h`; at 40%, `W ≈ 1.2 km/h`. The function is anisotropic: uphill and downhill are not symmetric, and the fastest speed is on a slight downhill (`S ≈ -0.05`).
3. **Land cover friction.** Multiply the Tobler time by a surface factor:

| Land cover | Time multiplier **[ASSUMPTION]** | Rationale |
|---|---|---|
| Path, track, bare ground | 1.00 | Baseline hiking |
| Grassland, shrub | 1.10–1.15 | Vegetation, uneven ground |
| Agriculture | 1.15–1.20 | Fences, irrigation, crops |
| Forest | 1.30–1.45 | Undergrowth, route finding |
| Built-up | 1.05–1.10 | Walls, detours |
| Wetland / water | 2.00 or impassable | Cross only at bridges/fords |

4. **River crossings.** Add a fixed penalty at stream crossings (proposed +10 min moderate, +25 min severe) or mark the cell impassable if the crossing is not on a bridge/ford. Do not let the least-cost path "walk on water".
5. **Season.** Multiply earth-track and path costs by a winter factor and add snow penalties above an elevation threshold (Section 5.4).
6. **Resolution.** 30 m over 16,157 km² is about 18 million cells. That is manageable, but process by province or tile and cache intermediate results. A 90 m surface is acceptable for exploration, not for final numbers.

**Output:** a cost raster in **seconds per metre** for each season, plus a friction raster and a metadata file recording every parameter.

### 5.2 Anisotropic walking and the multi-source trick

The naive approach — run a least-cost path from each of the 3,020 douars — is both slow and unnecessary. The efficient approach is to compute **accessibility surfaces from the destinations**, not from the origins.

- Run an anisotropic cost-distance (GRASS `r.walk` or an equivalent) with **all road cells as sources**. One pass gives the walking time from every cell in the region to the nearest drivable road.
- Run the same with **all schools of a given type as sources**, all health centres, all hospitals. That is a handful of passes, not 3,020.
- Sample the resulting surfaces at the douar points.

**Direction convention.** `r.walk` accumulates cost from the start cells outward. For a douar→road trip, build the friction surface for the direction of travel (or reverse the slope sign) rather than assuming the surface is symmetric. Check the convention on a known slope before running the region.

This turns the computation from "3,020 routing problems" into "4–6 raster passes per season". It is the single most important engineering decision in the access engine.

**Why anisotropy matters.** A symmetric distance transform treats uphill and downhill as equal. In the Rif, that can understate a 400 m climb by 30–50%. Use an anisotropic solver, or at minimum apply a slope-dependent correction to a symmetric cost surface and document the bias.

**Caching.** Store each surface as a Cloud-Optimized GeoTIFF (COG) with a scenario ID, a parameter hash and a creation date. Recompute only when an input or a parameter changes.

### 5.3 Two-leg multimodal trip

A douar is rarely on a drivable road. The real trip is:

1. **Walk** from the douar to a road access point (the "gateway").
2. **Drive** from the gateway to the facility.

The correct total time is the minimum over all plausible gateways:

```
T(i, f, season) = min over g in G(i) [ W(i, g, season) + D(g, f, season) ]
```

where `i` is the douar, `f` the facility, `g` a gateway, `W` the walk time and `D` the drive time.

```mermaid
flowchart LR
  D["Douar centroid"] --> W["Walk leg<br/>anisotropic cost surface"]
  W --> G1["Gateway 1"]
  W --> G2["Gateway 2"]
  W --> G3["Gateway k"]
  G1 --> R["Road graph<br/>drive times"]
  G2 --> R
  G3 --> R
  R --> F["Facility<br/>school / health centre / hospital"]
  F --> T["Total time =<br/>min over gateways<br/>(walk + drive)"]
```

**Two levels of implementation:**

| Level | Method | Accuracy | Cost | When to use |
|---|---|---|---|---|
| **Screening** | Walk to the *nearest* road cell, then drive from that gateway | Upper bound; can miss a better gateway on the other side of a ridge | Low | Whole region, first pass |
| **Refined** | For each douar, select the k nearest gateways (k = 5–10), compute walk time to each, build a multimodal graph and run multi-source Dijkstra from facilities | Exact within the k-gateway set | Moderate | Pilot province, final results, top-ranked douars |

The refined method is worth the effort because the nearest road is often not the best road. A douar may be 10 minutes from an earth track that leads nowhere, and 25 minutes from a paved road that reaches the hospital in 40 minutes. The nearest-gateway approximation would choose the track.

**Gateway generation.** Place gateway nodes every 100–250 m along the drivable network, at road junctions and at the boundary between paved and unpaved segments. Do not use every OSM node; the graph becomes unnecessarily large.

**Drive times.** Use a road graph with speed by class and surface. OSRM or Valhalla are fast; NetworkX is enough for a pilot. Apply winter penalties to unpaved and minor roads.

### 5.4 Winter scenarios

Winter is not a forecast. It is a set of scenarios that bracket plausible conditions. Present three, and show how the ranking changes.

| Scenario | Trigger | Earth track / path | Paved road | Stream crossing | Snow **[ASSUMPTION]** |
|---|---|---|---|---|---|
| **Summer** | Dry season | ×1.0 | ×1.0 | 0 | 0 |
| **Moderate winter** | Typical wet season | ×1.4–1.8 | ×1.1–1.2 | +10–15 min or closed | +30% above 1,200 m |
| **Severe winter** | Exceptional storm | ×2.0–2.5 | ×1.2–1.4 | +25 min or closed | +60% above 1,500 m; impassable above 2,000 m |

**How to calibrate:** ask 10–20 local contacts (teachers, health workers, drivers, associations) which tracks close in winter, for how long, and what the detour is. Use their answers to set the ranges, not to claim precision. A scenario with a documented range is more credible than a single number with false precision.

**What to report:** the **winter penalty** (the increase in travel time between summer and moderate winter), and the number of people who cross a critical threshold only in winter. The second number is often the headline: "1,840 people are within 60 minutes of a health centre in summer; after the winter scenario, 1,210 of them are no longer."

### 5.5 Capacity-aware access (E2SFCA)

Travel time alone treats a crowded facility as if it were empty. A health centre with two staff serving 20,000 people is not equivalent to one with eight staff serving 6,000. The enhanced two-step floating catchment area (E2SFCA) corrects for this.

**Step 1 — supply-to-demand ratio for each facility:**

```
R(j) = S(j) / ( Σ_k W(t(k,j)) * P(k) )
```

**Step 2 — access score for each population location:**

```
A(i) = Σ_j W(t(i,j)) * R(j)
```

**Decay function:**

```
W(t) = exp(-0.5 * (t / σ)^2)   for t ≤ t_max
W(t) = 0                        otherwise
```

`S(j)` is the facility supply (staff, beds, classrooms or a type-based proxy), `P(k)` the population of demand point `k`, `t` the travel time and `σ` the decay parameter (e.g. 30 minutes for a health centre, 60 for a hospital).

**Supply proxies when capacity is missing:**

| Facility type | Preferred supply | Fallback proxy **[ASSUMPTION]** |
|---|---|---|
| Hospital | Beds, doctors | 1.0 (normalised by type) |
| Health centre | Staff, consultations | 0.5 |
| Dispensaire | Staff | 0.2 |
| Primary school | Teachers, classrooms | 1.0 |
| Collège | Teachers, classrooms | 1.0 |

Document the proxy and run a sensitivity test. The ranking should not flip when the proxy changes by ±30%. If it does, the result is not robust enough to present as a finding.

### 5.6 Outputs and uncertainty

| Output | Format | Consumer |
|---|---|---|
| Access surface by service and season | COG | Map, sampling |
| Per-douar access table | Parquet | M1, dashboard |
| Gateway table | Parquet | Routing, refinement |
| Facility table with capacity | PostGIS | E2SFCA, optimiser |
| Scenario metadata | JSON | Reproducibility |
| Uncertainty table | Parquet | Reports, sensitivity |

**Sources of uncertainty to carry forward:**

- DEM vertical error and slope error.
- OSM completeness (unmapped tracks make a douar look better connected than it is).
- Douar location confidence (Section 4.2).
- Winter factor uncertainty.
- Facility capacity proxies.
- Mode assumptions (walking only; no mules, motorcycles or informal transport).

Do not collapse these into a single "confidence" number. Report them separately and combine them only in the final uncertainty statement.

---

## 6. M1 — Village access and need model (R1)

### 6.1 Role

M1 is **not** the definition of isolation. It is the estimator, calibrator and generaliser. Its job is to answer three questions:

1. Given the features we can measure, what is the likely access time and isolation score for this douar, **including where the GIS data is incomplete**?
2. What is the probability that this douar exceeds a policy threshold, with a calibrated uncertainty?
3. Which service gap should be addressed first, given the population, vulnerability and existing supply?

This framing keeps the policy definition transparent and still gives ML a real job.

### 6.2 Inputs

M1 sees the per-douar feature table from Section 4.4, grouped into:

| Group | Features |
|---|---|
| **Access** | Walk time to road, drive time to each service, E2SFCA score, winter penalty, number of facilities within 10/20/30 km |
| **Terrain** | Mean/max slope, elevation, ruggedness, share of slope > 15%, cost-surface statistics in a 1 km buffer |
| **Land and water** | Land cover shares, distance to river, stream density, flood exposure |
| **Population** | Population, households, age structure, share female, douar type (grouped/dispersed) |
| **Vulnerability** | Illiteracy, disability, housing quality, water and electricity access, poverty proxy |
| **Spatial context** | Population within 5/10/15 km, mean access of neighbouring douars, distance to commune centre, road density |
| **Climate** | Rainfall, rainy days, snow days, heat days |
| **Confidence** | Douar location confidence, OSM completeness, facility match confidence |

**Task-dependent inputs.** The table lists the available features, not the features for every target. When M1 predicts an access time, the corresponding GIS access feature must be excluded from the inputs, or the model must be framed as a **residual correction** on the GIS baseline. When M1 predicts a need or a gap, the access features are legitimate inputs because the target is not the access time itself.

### 6.3 Outputs

| Output | Definition | Use |
|---|---|---|
| **Access vector** | Estimated travel time to each service tier, with a prediction interval | R1, ranking |
| **Isolation score** | 0–100, following the transparent index, with a model-based correction where data is missing | R1 |
| **Isolation probability** | Calibrated probability that the douar exceeds the policy threshold on at least one critical service | Flag, prioritisation |
| **Need vector** | For each service tier: gap, priority, recommended intervention family | R1, R2 input |
| **Reason codes** | The 3–6 features that most increase the score, in human-readable form | Dashboard, report |
| **Uncertainty** | Interval width, location confidence, data-quality flag | Trust |

### 6.4 Supervision strategy

This is the part that most hackathon ML projects get wrong. There is no clean label for "isolated". The strategy must be explicit.

**Layer 1 — weak supervision from the GIS oracle.** The access engine produces a measured access time for every douar where the data exists. Use it as the target for the **access-time task**, with the corresponding access feature excluded from the inputs (or frame the model as a residual correction on the GIS baseline). This is legitimate: M1 is learning to approximate a deterministic computation from features, which is useful when the computation is expensive or when some inputs are missing. But it is **not** independent evidence that the model is right. It is a surrogate.

**Layer 2 — field calibration.** Collect observed travel times and perceived access for 20–40 douars through teachers, health workers, associations and drivers. Use this sample to:
- estimate the bias of the access engine (it may be optimistic where tracks are unmapped);
- calibrate the isolation probability;
- validate the reason codes with the people who live there.

**Layer 3 — external validation.** Use independent indicators that were not used to build the model:
- HCP's commune-level "distance moyenne des logements à la route goudronnée";
- school enrolment rates by commune (low enrolment in high-barrier communes is corroborating, not proof);
- health facility utilization if available;
- the Ministry's planned investments, if they can be obtained.

**Spatial cross-validation.** Do not use random k-fold. Access times are spatially autocorrelated; a random split leaks information from neighbouring douars into the test set and produces optimistic metrics. Use **spatial block cross-validation**: hold out entire communes or provinces, train on the rest, and report the error on the held-out blocks.

**The rule to state in the report:** *the isolation flag is a policy rule; M1 estimates the inputs to that rule and the probability that a douar crosses it. We do not train a classifier on the flag and then evaluate it on the same flag.*

### 6.5 Model choice

| Choice | Recommendation | Why |
|---|---|---|
| **Algorithm** | LightGBM or CatBoost, multi-output or one model per target | Strong on tabular data, fast, handles missing values, explainable |
| **Uncertainty** | Quantile regression (e.g. 10th/50th/90th percentile) or conformal prediction | Gives intervals, not false certainty |
| **Explainability** | SHAP values + reason codes | A planner needs to know *why* |
| **Spatial features** | Neighbourhood aggregates, graph distance to facilities, road density | Captures context that a per-village model misses |
| **Optional** | A graph neural network over the douar adjacency graph | Only if the simpler model plateaus and time allows |
| **Not recommended** | A deep neural network on 3,020 rows | Overfits, hard to explain, no clear gain |

### 6.6 Calibration, uncertainty and explanations

- **Probability calibration.** If the output is a probability, calibrate it with isotonic regression or Platt scaling on the field sample. Report a reliability curve. A model that says "80% isolated" should be right about 80% of the time.
- **Prediction intervals.** Use quantile regression or conformal prediction. Report the interval, not only the point estimate.
- **Reason codes.** For each douar, return the top positive contributors to the score in plain language: `walk_to_road_60_min`, `health_centre_over_threshold_by_50_min`, `no_paved_road_within_4.2_km`.
- **Counterfactuals.** For the top-ranked douars, show what would change the flag: "a 3.1 km track upgrade would bring this douar within 60 minutes of a health centre". This is what makes the tool actionable.

### 6.7 Evaluation

| Target | Metric | Why |
|---|---|---|
| Access time | MAE, RMSE, bias, 90% interval coverage | Accuracy and honesty |
| Isolation ranking | AUROC, AUPRC, precision@20, recall@20 | Planners act on the top of the list, not on all 3,020 |
| Calibration | Brier score, reliability curve | A probability must mean something |
| Need ranking | NDCG@k, recall of field-identified needs | The ranking must match what locals report |
| Robustness | Performance under spatial block CV, winter scenarios, ±30% capacity proxies | Avoid a fragile result |
| Fairness | Error by province, douar type, population size | Do not systematically fail the smallest douars |

### 6.8 Failure modes and guards

| Failure mode | Symptom | Guard |
|---|---|---|
| **Circular labels** | Excellent metrics, no real validation | Separate the rule from the estimator; field sample; external indicators |
| **Target leakage** | The GIS access time is also an input to the model that predicts it | Task-specific feature sets; residual formulation; ablation tests |
| **Spatial leakage** | Random CV much better than spatial CV | Spatial block CV |
| **Extrapolation** | Confident predictions in unmapped areas | Report location confidence; widen intervals; flag unlocated douars |
| **Proxy capture** | The model learns "distance to commune centre" instead of access | Ablation tests; SHAP review; remove leaky features |
| **Capacity proxies dominate** | Ranking flips when the proxy changes | Sensitivity analysis; report ranges |
| **Overfitting** | 3,020 rows, many features | Regularisation, feature selection, simple model |

### 6.9 Model card

| Field | Content |
|---|---|
| **Name** | M1 — Village access and need model |
| **Purpose** | Estimate access times, isolation score and need vector for every douar; fill gaps in the GIS data; provide calibrated uncertainty |
| **Inputs** | Per-douar feature table (Section 4.4) |
| **Outputs** | Access vector, isolation score and probability, need vector, reason codes, uncertainty |
| **Training data** | GIS-derived access times (weak labels), field sample (20–40 douars), external indicators |
| **Not trained on** | The policy flag itself, or the final investment decision |
| **Metrics** | MAE/RMSE on access time, AUPRC/precision@k on ranking, Brier score on probability, spatial block CV |
| **Limitations** | Unmapped tracks, douar location error, facility capacity proxies, winter factors, no mode other than walking |
| **Ethical risks** | Stigmatising douars as "isolated"; false precision; allocation bias against small or remote settlements |
| **Mitigations** | Confidence tiers, reason codes, community validation, no automatic budget allocation |

---

## 7. M2 and the placement optimiser (R2)

### 7.1 The correction

The whiteboard says M2 takes the outputs of multiple villages plus terrain and weather and outputs where to build. At the **system** level, that is right. At the **model** level, it conflates two different problems:

1. **Where is it feasible and plausible to build?** This is a prediction problem. It can use ML.
2. **Which set of sites should we choose under a budget and equity rule?** This is a combinatorial optimisation problem. It needs OR, not ML.

A model that outputs latitude and longitude cannot guarantee a budget, a maximum travel time, a minimum catchment or a capacity constraint. It also has no labels of "optimal location" to learn from. The correction is to split the problem:

```
M2 scores candidate sites  →  the optimiser selects the portfolio  →  R2
```

| Approach | Enforces budget | Enforces max time | Handles capacity | Explainable | Verdict |
|---|---|---|---|---|---|
| Coordinate regression | No | No | No | Weak | **Reject** |
| Suitability model + MCLP/p-median/CFLP | Yes | Yes | Yes | Yes | **Adopt** |
| Reinforcement learning / neural combinatorial optimisation | Soft | Soft | Hard to guarantee | Weak | Research, not a hackathon |

### 7.2 Candidate sites

The optimiser chooses from a finite set of candidate sites. Generating that set well is half the work.

**Generation rules:**

- Start from a grid (500 m or 1 km) or from settlement cluster centroids.
- Keep cells with slope below a threshold (e.g. 15%) and not in a flood zone.
- Exclude protected areas (WDPA), water bodies, and land cover unsuitable for construction.
- Require proximity to a road (e.g. < 2 km) and to a settlement cluster.
- Require a minimum population within a catchment (e.g. 1,500 people within 30 minutes).
- Add existing facility sites as expansion candidates.
- Deduplicate: one candidate per 1–2 km radius.

**Expected size:** a few hundred to a few thousand candidates for the whole region. That is small enough for an exact MCLP with sparse coverage sets.

```mermaid
flowchart LR
  A["Village needs<br/>R1"] --> D["Demand matrix<br/>population x vulnerability"]
  B["Terrain, land cover,<br/>flood, roads, protected areas"] --> C["Candidate site grid"]
  C --> S["M2 suitability<br/>0-1 + reasons"]
  S --> F["Feasible sites"]
  D --> O["Travel-time matrix<br/>site x douar"]
  F --> O
  O --> OPT["OR optimiser<br/>MCLP / p-median / CFLP"]
  BUD["Budget, equity,<br/>capacity"] --> OPT
  OPT --> R2["R2 portfolio<br/>+ Pareto frontier"]
```

### 7.3 M2 — Site suitability model

**Purpose:** estimate the probability that a candidate site is suitable for a given facility type, and explain why. It is a **feasibility prior**, not the final choice.

**Labels:**

- **Positive:** existing facilities of the same type (from the resolved facility table).
- **Pseudo-absence:** random points stratified by terrain and accessibility, or points far from any existing facility of that type.

**Features:**

| Group | Examples |
|---|---|
| **Terrain** | Slope, elevation, ruggedness, aspect, share of flat land in a 500 m buffer |
| **Land** | Land cover, distance to built-up area, building density, land-use constraints |
| **Water** | Flood exposure, distance to river, water access |
| **Access** | Distance to road, road class, distance to settlement, travel time to commune centre |
| **Population** | Population within 15/30 minutes, vulnerability, age structure |
| **Competition** | Distance to the nearest facility of the same type, capacity of nearby facilities |
| **Climate** | Rainfall, snow days, heat, erosion risk |
| **Protected areas** | Distance to WDPA polygons, heritage sites |

**Leakage guard.** When computing "distance to the nearest facility of the same type" for a positive site, exclude the site itself and use the second-nearest facility. Otherwise the model trivially learns that distance zero means positive.

**Model:** LightGBM or a MaxEnt-style presence model. Output a suitability score in [0, 1] and SHAP reasons.

**Critical caveat:** existing facilities were not placed by an optimiser. They reflect history, land availability, politics and administrative convenience. The model learns **where facilities tend to be**, not **where they should be**. Use it to filter out implausible sites and to explain feasibility, and let the optimiser make the normative choice. If the model says a site is unsuitable, check whether the reason is physical (slope, flood) or historical (no facility was ever built there).

**Validation:** spatial cross-validation, and **backtesting**: hide a subset of existing facilities, train M2 without them, and check whether the model assigns high suitability to the held-out locations. A high hit rate is evidence of plausibility, not proof of optimality.

### 7.4 Placement optimiser

The core formulation is the **maximal covering location problem (MCLP)**:

```
maximise   Σ_i a_i * y_i
subject to y_i ≤ Σ_{j in N_i} x_j        for every demand point i
           Σ_j c_j * x_j ≤ B              budget
           Σ_j x_j ≤ p                    maximum number of facilities
           x_j, y_i ∈ {0, 1}
```

where:

- `i` indexes douars (demand points), `j` indexes candidate sites;
- `a_i` is the weighted demand (population × vulnerability weight);
- `N_i` is the set of sites within the threshold travel time of douar `i`;
- `x_j = 1` if a facility is built at site `j`;
- `y_i = 1` if douar `i` is covered;
- `c_j` is the cost of site `j`; `B` is the budget; `p` is the maximum number of facilities.

**Alternative formulation — p-median:**

```
minimise   Σ_i Σ_j a_i * t_ij * z_ij
subject to Σ_j z_ij = 1                  each douar assigned to one facility
           z_ij ≤ x_j
           Σ_j x_j = p
```

MCLP maximises the number of people within a threshold. p-median minimises the average travel time. They can produce different plans. Run both and show the difference; it is a useful illustration of the efficiency–equity trade-off.

**Additional constraints to support:**

- **Equity:** coverage of the bottom vulnerability quintile ≥ q; maximum travel time ≤ τ_max; Gini ≤ g.
- **Capacity:** assigned demand ≤ facility capacity (capacitated facility location).
- **Type compatibility:** a hospital cannot be replaced by a dispensaire; a primary school cannot serve collège pupils.
- **Existing facilities:** fixed open, with their current capacity; the optimiser adds to them, it does not ignore them.
- **Budget:** capital cost + recurrent cost (staff, equipment, maintenance) over a planning horizon.
- **Road upgrades:** a road segment changes the travel-time matrix for many douars. Handle it as a separate intervention with a precomputed coverage gain per segment, or solve a two-stage problem (road first, then facility).
- **Political constraints:** one facility per commune, or a maximum share of the budget per province. Make them explicit and adjustable.

**Solver:** OR-Tools CP-SAT for the binary models, or PuLP/HiGHS for linear relaxations. With 3,020 demand points and a few hundred candidate sites, MCLP is tractable. Use sparse coverage sets (only sites within the threshold) to keep the model small.

**What the optimiser must return:**

- the selected sites and their facility types;
- the coverage gain and cost per person reached;
- the distributional impact (bottom quintile, worst-off douar, Gini);
- the binding constraints ("the budget, not the terrain, is what limits coverage");
- a comparison with the next-best plan.

### 7.5 Equity and multi-objective optimisation

"Close to all villages equally" is not a usable objective. Replace it with three explicit quantities:

| Dimension | Metric | Example target |
|---|---|---|
| **Efficiency** | Population-weighted coverage within the threshold | Maximise |
| **Equity** | Coverage of the bottom vulnerability quintile; maximum travel time; Gini | Constraints or objectives |
| **Cost** | Capital + recurrent cost; cost per person reached | Minimise or budget |

**Three plans to show:**

| Plan | Objective | Typical result |
|---|---|---|
| **Efficient** | Maximise total coverage | Reaches the most people, may leave the worst-off behind |
| **Balanced** | Maximise coverage subject to a bottom-quintile constraint | Slightly lower total, much better equity |
| **Equity-first** | Minimise the maximum travel time or the equity gap | Reaches the worst-off, higher cost per person |

This is the most persuasive part of the demo. A jury understands "this plan reaches 3,000 more people, but this one cuts the worst-off gap in half for the same budget". That is a real planning decision, not a model output.

### 7.6 Validation by backtesting

Siting models are hard to validate because there is no ground truth for "the best site". Use three tests:

1. **Rediscovery test.** Hide a subset of existing facilities, run the optimiser without them, and check whether it would place a site near them. Report the hit rate within 2/5/10 km and the rank of the true site. This tests plausibility, not optimality.
2. **Expert review.** Ask a health or education planner to review the top 10 sites. Record whether they agree, disagree, and why. Disagreements are findings, not failures.
3. **Sensitivity test.** Vary the thresholds, the budget, the vulnerability weights and the capacity proxies. A plan that survives ±30% changes is robust; a plan that flips is a warning.

### 7.7 Model card

| Field | Content |
|---|---|
| **Name** | M2 — Site suitability model (with the placement optimiser) |
| **Purpose** | Score candidate sites for feasibility; support the selection of a facility portfolio under budget and equity constraints |
| **Inputs** | Terrain, land cover, roads, population, existing facilities, protected areas, climate |
| **Outputs** | Suitability score and reasons per site; selected portfolio and metrics from the optimiser |
| **Training data** | Existing facility locations (positives), pseudo-absences, physical constraints |
| **Not trained on** | "Optimal" locations (they do not exist as labels) |
| **Metrics** | Spatial CV AUC, backtesting hit rate, expert agreement, coverage gain, cost per person, equity impact |
| **Limitations** | Historical placement bias, land tenure not modelled, construction cost uncertainty, political constraints not in the data |
| **Ethical risks** | Reinforcing existing spatial inequalities; ignoring informal land rights; over-prioritising easy-to-reach sites |
| **Mitigations** | Feasibility-only role, explicit equity constraints, expert review, transparency about historical bias |

---

## 8. R3 — Mobile convoys

### 8.1 A different problem

A fixed facility is a **location** decision. A mobile convoy is a **routing and scheduling** decision. It answers: which douars should a vehicle visit this month, in what order, with what capacity, and how often? It is closer to a delivery route than to a construction plan.

Trying to fold convoys into R2 produces a category error: the optimiser would choose a "site" for something that moves. Keep it separate.

### 8.2 Need proxy

Without real-time patient data, the system cannot know who is sick today. It can estimate **priority for a visit** from observable and predicted factors:

| Factor | Weight **[ASSUMPTION]** | Rationale |
|---|---|---|
| Isolation score (R1) | 0.35 | The core access gap |
| Vulnerability (elderly, children, disability, maternal risk) | 0.25 | Who bears the cost of the gap |
| Distance to the nearest fixed health facility | 0.15 | The convoy substitutes for a missing service |
| Winter penalty / road passability | 0.10 | A visit is only useful if the vehicle can arrive |
| Service gap (no health centre, no dispensaire) | 0.10 | The convoy fills a specific gap |
| Population size | 0.05 | Efficiency of the visit |

The weights are a policy choice. Make them visible and adjustable. Do not present the score as a medical triage tool.

### 8.3 Routing model

This is a **prize-collecting vehicle routing problem** (also called orienteering with capacity and time windows):

```
maximise   Σ_i prize_i * v_i - λ * travel_cost
subject to each route duration ≤ H
           total demand served ≤ vehicle capacity
           v_i ∈ {0, 1}, each douar visited at most once per period
           route continuity and time windows
```

- `prize_i` is the priority score from Section 8.2.
- `H` is the maximum route duration (e.g. 8 hours per day, or 2 days for a remote circuit).
- `λ` controls the trade-off between visiting more villages and spending less time on the road.
- Capacity can be consultations per day, staff time, or vaccine/medicine doses.

**Solver:** OR-Tools routing library. For 50–200 candidate douars and one or two vehicles, this is fast.

**Multi-period extension:** a monthly or seasonal schedule. A village may need a visit every month, every two months, or only in winter. Add a frequency requirement and a fairness constraint (no village skipped two periods in a row).

### 8.4 Limits

- **No real-time need.** The system recommends priority circuits, not live dispatch. Say this explicitly in the interface.
- **No diagnosis.** The convoy's clinical decisions belong to the health staff, not the model.
- **Vehicle and staff data are required.** Without them, the output is a ranked list, not a route.
- **Road passability is seasonal.** A winter circuit may be impossible even if the priority score is high. Use the winter road graph.
- **Coordination with existing mobile units.** The Ministry and NGOs may already run caravans. The tool should optimise within that operational reality, not invent a parallel service.

### 8.5 Output

The R3 contract in Section 3.5. In the dashboard: a map of circuits, a timetable, a list of served and unserved douars, and the reason for each exclusion.

---

## 9. Product

### 9.1 Personas

| Persona | Job to be done | What they need from the tool |
|---|---|---|
| **Regional council planner** | Allocate a rural investment budget across communes | Ranking, cost per person reached, equity impact, comparison of intervention types |
| **Provincial health delegate** | Decide where to add a health centre or a mobile unit | Douars beyond the threshold, candidate sites, staffing implications, convoy circuits |
| **Education directorate (AREF)** | Update the school map and transport | School-age population, travel times, collège/lycée gaps, boarding and transport options |
| **Commune president** | Argue for a road, a school or a clinic | A local diagnosis with reasons and a credible cost estimate |
| **NGO / partner** | Target a mobile clinic or a caravan | Priority douars, routes, seasonal access |
| **HCP analyst** | Check the method and reuse the data | Methodology, data provenance, reproducibility, uncertainty |

### 9.2 Screens

| Screen | Content | Primary user |
|---|---|---|
| **Regional overview** | Choropleth of isolation, commune ranking, filters by province/service/season, headline Isolation Gap | Regional council, HCP |
| **Douar profile** | Access times by service and season, isolation score, reasons, population and vulnerability, nearest facilities, confidence | All |
| **Siting studio** | Candidate sites, suitability, budget slider, facility type, equity constraint, optimiser run, coverage and equity metrics | Health and education planners |
| **Intervention comparison** | Road vs school vs clinic vs convoy, cost per person reached, Pareto frontier | Regional council |
| **Convoy planner** | Circuits, timetable, served and unserved douars, winter passability | Health delegate, NGO |
| **Method and data** | Data sources, dates, licenses, model cards, uncertainty, limitations | HCP, jury, sceptical users |

### 9.3 A decision walkthrough

```mermaid
sequenceDiagram
  actor P as Provincial planner
  participant UI as Dashboard
  participant API as Scenario API
  participant SOLVER as Optimiser
  participant DB as PostGIS
  P->>UI: Select province, budget, equity rule
  UI->>API: POST /scenarios
  API->>DB: Load douars, facilities, travel times
  API->>SOLVER: Solve MCLP with constraints
  SOLVER-->>API: Sites, coverage, equity metrics
  API-->>UI: R2 plan + Pareto frontier
  UI-->>P: Map, ranking, one-page brief
  P->>UI: Compare with a mobile convoy
  UI->>API: POST /convoy/plan
  API-->>UI: R3 circuits + unmet need
```

**Narrative for the demo:**

> The provincial health delegate of Chefchaouen has 8 million MAD for 2027. She opens RifAccess, selects the province, sets a constraint that no douar should be more than 90 minutes from a health centre, and runs the optimiser. The tool proposes three plans: efficient, balanced and equity-first. She chooses the balanced plan. It adds two health centres and upgrades one dispensaire, reaching 3,100 additional people and cutting the worst-off gap by 18 points. She then compares it with a monthly convoy for the douars that will remain beyond 90 minutes. The convoy reaches 900 people at a lower cost, but it does not replace a fixed facility. She exports a one-page brief for the regional council.

This is the story the jury should remember.

### 9.4 API surface

| Endpoint | Method | Purpose |
|---|---|---|
| `/douars` | GET | List and filter douars by commune, province, isolation, service gap |
| `/douars/{id}` | GET | Full R1 diagnosis |
| `/access-surface` | GET | Access raster by service and season (COG) |
| `/facilities` | GET | Facility list with type, capacity, confidence |
| `/scenarios` | POST | Create a scenario (budget, objective, constraints) |
| `/scenarios/{id}` | GET | Scenario status and results |
| `/optimise` | POST | Run MCLP / p-median / CFLP |
| `/convoy/plan` | POST | Run the R3 routing model |
| `/methodology` | GET | Model cards, parameters, data sources |
| `/health` | GET | Service status |

### 9.5 Trust

Trust is a product feature, not a paragraph in the report. The interface must show:

- **Provenance:** where each layer comes from, when it was updated, under which license.
- **Confidence:** douar location confidence, access-time interval, facility match confidence.
- **Reasons:** why a douar is flagged, why a site is recommended, why a douar is excluded from a convoy.
- **Sensitivity:** what happens if the threshold moves by ±15 minutes, the winter factor by ±30%, or the budget by ±20%.
- **Limits:** a visible "what this tool does not do" panel. It does not allocate budgets, diagnose patients, or replace field verification.

A tool that states its limits is more credible than one that claims precision it does not have.

---

## 10. Reference stack

The stack is indicative. The architecture does not depend on a specific vendor, and the hackathon should choose the simplest tool that the team can operate.

### 10.1 Components

| Layer | Choice | Why | Alternative |
|---|---|---|---|
| **Ingestion** | Python + GDAL + osmium + DuckDB | Standard, fast, reproducible; DuckDB reads Parquet and GeoParquet without a server | QGIS for one-off checks |
| **Vector store** | PostGIS | Spatial queries, routing, scenario results | GeoPackage for a static demo |
| **Raster store** | Cloud-Optimized GeoTIFF on S3-compatible storage | Range reads, no tile server needed | GeoTIFF + GeoServer |
| **Feature store** | Parquet | Columnar, fast, versionable | PostGIS table |
| **Cost surface** | GRASS GIS `r.walk` | Mature anisotropic walking model | WhiteboxTools |
| **Road routing** | OSRM or Valhalla | Fast, production-grade | NetworkX for the pilot |
| **ML** | LightGBM + SHAP + MAPIE | Tabular, explainable, prediction intervals | CatBoost, scikit-learn |
| **Optimisation** | OR-Tools CP-SAT + routing | Coverage/siting + VRP in one library | PuLP + HiGHS |
| **API** | FastAPI + Pydantic | Typed, fast, OpenAPI for free | Django REST |
| **Frontend** | Next.js + MapLibre GL JS + deck.gl | Map-centric, fast, good for large layers | SvelteKit + Leaflet |
| **Charts** | Recharts or Vega-Lite | Simple, accessible | D3 |
| **Orchestration** | Makefile + GitHub Actions | Reproducible, low overhead | Prefect or Dagster |
| **Hosting** | Fly.io/Render + Vercel + S3-compatible | Cheap, fast to deploy | One virtual machine |
| **Documentation** | MkDocs Material | Method and data portal | Docusaurus |

### 10.2 Deployment

```mermaid
flowchart TB
  subgraph EDGE["Edge"]
    CDN["CDN<br/>PMTiles, COG, static"]
  end

  subgraph APP["Application"]
    WEB["Next.js"]
    API["FastAPI"]
    WORKER["Batch workers"]
  end

  subgraph DATA["Data"]
    PG["PostGIS"]
    S3["Object storage"]
    REDIS["Redis"]
  end

  USERS["Users"] --> CDN
  USERS --> WEB
  WEB --> API
  API --> REDIS
  API --> PG
  API --> S3
  WORKER --> PG
  WORKER --> S3
```

**Principle:** precompute the expensive, stable things (access surfaces, R1, feature tables); compute the scenario-dependent things (R2, R3) on demand. A planner changing a budget slider should wait seconds, not minutes.

### 10.3 Scale and performance

| Item | Size | Implication |
|---|---|---|
| Douars | ≈3,020 | Small enough for a per-douar feature table and exact MCLP |
| Communes | 146 | Spatial block CV and aggregation are cheap |
| Raster cells at 30 m | ≈18 million | Tile by province; cache; use COG |
| Access surfaces | 5 service sets × 3 seasons | ≈15 passes, not 3,020 |
| Candidate sites | 500–2,000 | Sparse MCLP is tractable |
| MCLP matrix | 3,020 × 2,000 | Use sparse coverage sets; solve in seconds to minutes |
| Frontend layers | PMTiles + COG | No dynamic tile server required |

**If the computation is too slow:** reduce the DEM to 90 m for exploration, run the final numbers at 30 m on the pilot province, and cache every intermediate. Do not compromise on the anisotropy or the two-leg logic; those affect the result more than the resolution.

### 10.4 Reproducibility

- **One command per stage:** `make data`, `make surfaces`, `make features`, `make models`, `make evaluate`, `make serve`.
- **Parameter files** in `config/` with every threshold, weight and multiplier. No magic numbers in notebooks.
- **Data manifest** with URL, access date, license, file hash and version for every source.
- **Environment lockfile** (uv, Poetry or Conda) and a Docker image.
- **Tests for the quality gates** in Section 4.5. A failed gate stops the pipeline.
- **Notebooks for exploration only.** The pipeline is scripts; the results are generated, not copied by hand.
- **A method page** that a sceptical analyst can read without opening the code.

---

## 11. Validation and rigor

### 11.1 The validation ladder

| Level | What it tests | How | Output |
|---|---|---|---|
| **1. Consistency** | The data and the computation are internally coherent | Quality gates, unit tests, visual checks | Pass/fail |
| **2. Internal** | The model generalises to unseen places | Spatial block cross-validation by commune or province | MAE, RMSE, AUPRC, calibration |
| **3. External** | The result agrees with independent data | HCP road distance, school enrolment, facility utilization | Correlation, bias, disagreement map |
| **4. Field** | The result matches lived experience | 20–40 douars, interviews with teachers, health workers, associations, drivers | Observed vs predicted, error rate |
| **5. Backtesting** | The siting model is plausible | Hide existing facilities, re-run the optimiser, check rediscovery | Hit rate within 2/5/10 km |
| **6. Expert** | The result is usable and credible | 3–5 planners review the top 10 sites and the top 20 douars | Agreement rate, comments |
| **7. Sensitivity** | The conclusion is robust | Vary thresholds, weights, winter factors, capacity proxies, budget | Rank stability, top-20 overlap |

**The headline number must survive Level 3 and Level 4.** If it does not, it is a hypothesis, not a finding.

### 11.2 Metrics

| Output | Metric | Target **[ASSUMPTION]** |
|---|---|---|
| Access time | MAE vs field sample | < 15 min for the median douar |
| Access time | Bias | Within ±10 min |
| Isolation ranking | Precision@20 | > 0.7 against field-identified isolated douars |
| Isolation probability | Brier score | < 0.20; calibrated reliability curve |
| Need ranking | NDCG@10 | > 0.7 against field-identified priorities |
| Site suitability | Spatial CV AUC | > 0.75 |
| Siting | Backtesting hit rate within 5 km | > 0.5 (plausibility, not truth) |
| Investment plan | Coverage gain per million MAD | Reported, not targeted |
| Investment plan | Equity gap reduction | Reported, not targeted |
| Convoy | Share of priority douars served | > 0.8 within the route constraints |
| System | Reproducibility | One command, same numbers |

Do not overfit the targets. They are there to force a conversation about what "good" means, not to be gamed.

### 11.3 Sensitivity analysis

Run at least these variants and report how the ranking changes:

| Parameter | Range | What to report |
|---|---|---|
| Service thresholds | ±15 min | Change in isolated population, top-20 overlap |
| Winter factors | ±30% | Winter penalty, change in seasonal ranking |
| Capacity proxies | ±30% | Change in E2SFCA ranking |
| Vulnerability weights | ±20% | Change in priority ranking |
| Douar location confidence | High only vs all | Change in headline numbers |
| Budget | ±20% | Change in selected sites and coverage |
| Facility costs | ±30% | Change in cost per person reached |

Use **Spearman rank correlation** and **top-20 overlap** between variants. A plan that keeps the same top 20 under all variants is robust. A plan that reshuffles is a warning, not a failure; report it honestly.

### 11.4 Limitations to state in the report

| Limitation | What it means for the user | Mitigation |
|---|---|---|
| **Douar geolocation** | Some points may be displaced by 1–5 km; travel times and maps inherit the error | Confidence tiers, field sample, sensitivity |
| **OSM completeness** | Unmapped tracks make some douars look better connected than they are | Satellite-detected tracks, HCP road distance check, uncertainty |
| **Winter factors** | The winter scenarios are not forecasts | Present ranges, calibrate with local testimony |
| **Facility capacity** | E2SFCA uses type-based proxies where staffing data is missing | Sensitivity analysis, request Ministry data |
| **Walking only** | Mules, motorcycles and informal transport are not modelled | State the assumption; add a mode sensitivity if time |
| **Land tenure** | A site may be feasible on terrain but unavailable legally | Expert review, field check |
| **Political economy** | Budgets are not allocated by an optimiser alone | Present as decision support, not automatic allocation |
| **No real-time data** | The convoy module plans circuits, not live dispatch | State it in the interface |
| **Model uncertainty** | Predictions have intervals, not certainties | Always show the interval |

---

## 12. Ethics and do-no-harm

A tool that ranks places as "isolated" can be used to help them or to stigmatise them. The difference is in the framing, the governance and the interface.

| Risk | Who is affected | Mitigation |
|---|---|---|
| **Stigmatisation** | Douars labelled "isolated" may be portrayed as backward or unworthy of investment | Frame as an investment opportunity, not a deficit; avoid a public "worst villages" list without context; use "access gap" language |
| **Defunding** | A ranking can be used to justify closing a facility or moving a service | State that the tool does not allocate budgets; require a human decision; publish the assumptions |
| **False precision** | A map with 30 m pixels looks more accurate than the data warrants | Show confidence, intervals and limitations; use a separate panel for unlocated douars |
| **Allocation bias** | Coverage maximisation favours dense settlements and leaves small douars behind | Add equity constraints; report the bottom quintile; show the worst-off douar |
| **Data colonialism** | External teams extract data and publish maps without local ownership | Open licenses, local partners, capacity building, co-authorship with the regional directorate |
| **Privacy** | Facility capacity and health utilization can be sensitive | Aggregate; do not publish staff-level or patient-level data |
| **Land rights** | A site may be optimal on terrain but occupied or disputed | Field verification; do not present a site as "available" without a land check |
| **Political use** | The tool can be used to justify a pre-decided investment | Publish the method, the weights and the sensitivity; allow contestation |

**Do-no-harm checklist:**

- [ ] Every map has a confidence layer or an uncertainty statement.
- [ ] Every ranking can be decomposed into reasons.
- [ ] No individual or household data is published.
- [ ] The tool states what it does not do.
- [ ] Local partners are named and credited.
- [ ] The equity impact is shown next to the efficiency gain.
- [ ] The method and the data are open and reproducible.
- [ ] A human decision is required before any budget allocation.

---

## 13. Hackathon scope

### 13.1 Tiers

The existing plan already recommends tiers. The table below re-cuts them around the ML/OR deliverables; the dates and the feature-freeze discipline remain those of the existing plan.

| Tier | Scope | Output | When |
|---|---|---|---|
| **Tier 0 — demo-safe** | One pilot province, road + health centre, summer, R1 map with reasons | A credible 10-slide demo | 3–5 days |
| **Tier 1 — core** | All TTH, road + health centre + primary school, summer, M1, dashboard | R1 | 2 weeks |
| **Tier 2 — target** | Winter scenarios, hospital, M2 + MCLP for one facility type, R2, validation sample | R1 + R2 | 3–4 weeks |
| **Tier 3 — bonus** | R3 convoy circuits, Pareto frontier, what-if simulator, planner copilot | R1 + R2 + R3 | After Tier 2 is stable |

**Rule:** a clean Tier 2 beats an unfinished Tier 3. If you can add only one Tier 3 feature, add the **convoy circuit**. It is the most visually distinctive and the most human.

### 13.2 Schedule

| Week | Focus | Deliverable |
|---|---|---|
| **Week 1** | Data ingestion, commune crosswalk, douar geolocation, pilot province, cost surface | Data manifest, pilot access surface, geolocation confidence report |
| **Week 2** | Full TTH access engine, summer scenarios, E2SFCA, feature store, M1 | R1 for all douars, first map |
| **Week 3** | Winter scenarios, hospital and school tiers, M2, MCLP, R2, dashboard | R2 scenario, dashboard v1 |
| **Week 4** | Field validation, sensitivity, report, method page, pitch | Final deliverables |

**If the event follows the dates in the existing plan:** map Week 1 to Nov 2–8, Week 2 to Nov 9–15, Week 3 to Nov 16–22, Week 4 to Nov 23–30, and use Dec 1–13 for Tier 3 and rehearsals. If you are starting after Nov 18, compress Weeks 1–2 into the remaining days and protect two things above all: the validation sample and the demo.

**Feature freeze** at the end of Week 3. After that, fix and polish; do not add.

**If the event is only 7 days:**

| Day | Focus |
|---|---|
| 1 | Data, boundaries, douar geolocation |
| 2 | Cost surface, road graph, pilot access |
| 3 | Full-region summer access, R1 |
| 4 | M1, isolation index, map |
| 5 | M2, candidate sites, MCLP |
| 6 | Dashboard, scenario, validation |
| 7 | Story, deck, rehearsal |

Cut in this order if time runs out: R3, the Pareto frontier, the hospital tier, then reduce winter to a single moderate scenario. Never cut the confidence layer or the limitations.

### 13.3 Roles

| Role | Whiteboard label | Responsibility | Deliverable |
|---|---|---|---|
| **Spatial / ML lead** | ML ×1 | Access engine, cost surface, M1, validation | Surfaces, R1, model card |
| **ML / OR lead** | ML ×2 | M2, placement optimiser, R3 | R2, R3, model cards |
| **Backend / data lead** | Backend | Pipeline, PostGIS, API, deployment, reproducibility | Reproducible pipeline, API |
| **Frontend lead** | Frontend | Dashboard, maps, scenario UI, performance | Demo |
| **Design / product lead** | Design | UX, narrative, visuals, pitch, report | Deck, demo script |
| **Field validation (optional)** | — | 20–40 interviews, ground truth, local contacts | Validation report |

The access engine is the largest engineering task. The backend/data lead and the spatial/ML lead should own it together. Do not treat it as a preprocessing step.

### 13.4 Demo script (10 minutes)

| Time | Content | Visual |
|---|---|---|
| 0:00–1:00 | One douar: "2 km from a road on paper, 1h20 from a health centre in winter" | A single douar profile with reasons |
| 1:00–2:30 | The problem: classic indicators hide the real isolation | Isolation Gap chart |
| 2:30–4:30 | The method in one picture: terrain → cost surface → walk + drive → seasons | The four-loop diagram |
| 4:30–6:30 | Findings: how many people beyond 30/60/90/120 minutes, in which communes | Regional map and ranking |
| 6:30–8:00 | Live scenario: budget slider, equity constraint, three plans | Siting studio |
| 8:00–9:00 | Rigor: field validation, sensitivity, honest limits | Validation slide |
| 9:00–10:00 | Impact and next step: pilot with the regional directorate | One-page brief |

### 13.5 What would make this win or fail

| Win because | Fail because |
|---|---|
| One headline number that changes how people see the region | "We trained a neural network to output coordinates" |
| One live scenario that a planner can use | A beautiful map with no decision |
| One field story from a real douar | No validation, no ground truth |
| One honest limitation that shows maturity | Overclaiming precision |
| One clear ask: a pilot with the directorate | Trying to do everything and finishing nothing |
| A reproducible pipeline and open data | A demo that only works on the presenter's laptop |

---

## 14. Open decisions

| # | Decision | Options | Recommendation | Owner | Needed by |
|---|---|---|---|---|---|
| 1 | Pilot province | Chefchaouen, Al Hoceima, Tétouan | **Chefchaouen** if the team has field contacts (most mountainous); otherwise **Al Hoceima** | Lead | Week 1 |
| 2 | Service thresholds | Proposed 30/60/90/120 or custom | Start with the proposed values, validate with the directorates | Health/education advisors | Week 1 |
| 3 | Facility capacity | Ministry data, type proxies, mix | Proxies + sensitivity; request the Ministry data in parallel | Data lead | Week 2 |
| 4 | Douar geolocation | OSM only, settlement clusters, mix | Mix + confidence tiers; field-check a sample | Spatial/ML lead | Week 2 |
| 5 | M2 scope | Suitability only, + demand forecast | Suitability + exact optimiser; no demand forecast in the core | ML/OR lead | Week 2 |
| 6 | Convoy in the demo | Yes / no | Only if Tier 2 is stable | Product lead | Week 3 |
| 7 | Language | FR, AR, EN | FR + AR interface; EN documentation | Design lead | Week 3 |
| 8 | Licensing | Ookla NC, OSM ODbL, HCP terms | Avoid NC data for a commercial path; attribute ODbL; check HCP terms | Lead | Week 1 |
| 9 | Validation sample | 20, 40, 100 douars | 30–40, stratified by province and access level | Field lead | Week 2 |
| 10 | Theme framing | Existing theme vs proposed theme | Existing theme: territorial disparities + health/education access | Lead | Now |

**How to use this table:** each decision should be closed with a one-line rationale in the project log. "We chose Chefchaouen because we have three contacts there and it has the highest share of douars above 1,200 m" is a decision. "We chose Chefchaouen" is not.

---

## Appendix A — Formulas

**Tobler's hiking function**

```
W(S) = 6 * exp(-3.5 * |S + 0.05|)      [km/h]
S = Δh / Δx                            [rise / run]
t = 3600 / (W * 1000)                  [seconds per metre]
```

**Two-leg travel time**

```
T(i, f, season) = min over g in G(i) [ W(i, g, season) + D(g, f, season) ]
```

**E2SFCA**

```
R(j) = S(j) / ( Σ_k W(t(k,j)) * P(k) )
A(i) = Σ_j W(t(i,j)) * R(j)
W(t) = exp(-0.5 * (t/σ)^2)   for t ≤ t_max, else 0
```

**Isolation index**

```
d(i,s) = clip( (T(i,s) - τ(s)) / τ(s), 0, 1 )
I(i)   = 100 * ( Σ_s w(s) * d(i,s) ) * (1 + β * v(i)) / (1 + β)
```

**MCLP**

```
maximise   Σ_i a_i * y_i
subject to y_i ≤ Σ_{j in N_i} x_j        for every i
           Σ_j c_j * x_j ≤ B
           Σ_j x_j ≤ p
           x_j, y_i ∈ {0, 1}
```

**p-median**

```
minimise   Σ_i Σ_j a_i * t_ij * z_ij
subject to Σ_j z_ij = 1
           z_ij ≤ x_j
           Σ_j x_j = p
```

**Coverage gain**

```
ΔC = Σ_i a_i * [ 1(t_i_after ≤ τ) - 1(t_i_before ≤ τ) ]
```

**Cost per person reached**

```
CPP = cost / ΔC
```

**Gini of travel times**

```
G = Σ_i Σ_k |t_i - t_k| / (2 * n^2 * mean(t))
```

**Equity gap**

```
EG = coverage(top vulnerability quintile) - coverage(bottom vulnerability quintile)
```

---

## Appendix B — Data checklist

Use this as the working checklist for the pipeline.

**Administrative and population**

- [ ] Download the 146 commune polygons and the 8 province polygons.
- [ ] Crosswalk the 6 ambiguous commune names (`Sebt Azzinate`, `Ain Lahsan`, `Souk L'qolla`, `Sahel`, `Rissana Chamalia`, `Rissana Janoubia`).
- [ ] Load the ~3,020 douars with population, households, age structure and type.
- [ ] Geocode the douars with confidence tiers; document the method for each tier.
- [ ] Verify that the sum of douar populations matches the commune totals.

**Facilities**

- [ ] Download the MSPS hospital list 2025 and the ESSP 2025.
- [ ] Download the MENPS primary, collégial and qualifiant lists (July 2026).
- [ ] Download the OSM/HOT health and education facilities and healthsites.
- [ ] Resolve entities; one row per physical facility with provenance.
- [ ] Assign capacity or a type-based proxy; document the proxy.

**Terrain and environment**

- [ ] Download the Copernicus GLO-30 tiles for TTH.
- [ ] Build the slope and cost surface for summer.
- [ ] Add land cover friction (ESA WorldCover).
- [ ] Add river crossings and barriers (HydroSHEDS / OSM).
- [ ] Build the moderate and severe winter surfaces.
- [ ] Build the flood and protected-area masks for candidate sites.

**Roads and access**

- [ ] Build the road graph, classify drivable roads and surfaces.
- [ ] Generate gateway nodes along the drivable network.
- [ ] Run the access surfaces for road, primary school, collège, health centre and hospital.
- [ ] Compute the two-leg travel times.
- [ ] Compute E2SFCA scores.
- [ ] Produce the per-douar access table.

**Models and decisions**

- [ ] Build the feature store.
- [ ] Train M1; calibrate; produce R1.
- [ ] Generate candidate sites.
- [ ] Train M2; produce suitability scores.
- [ ] Run MCLP and p-median for at least one facility type; produce R2.
- [ ] Run the convoy model if time allows; produce R3.
- [ ] Run the sensitivity analysis.
- [ ] Collect the field validation sample.
- [ ] Write the method page and the limitations.

---

## Appendix C — Glossary

| Term | Meaning |
|---|---|
| **AREF** | Académie régionale d'éducation et de formation (regional education authority) |
| **CFLP** | Capacitated facility location problem |
| **CHIRPS** | Climate Hazards Group InfraRed Precipitation with Station data |
| **COG** | Cloud-Optimized GeoTIFF |
| **DEM** | Digital elevation model |
| **Douar** | Smallest rural settlement unit in the Moroccan census |
| **E2SFCA** | Enhanced two-step floating catchment area |
| **GHSL** | Global Human Settlement Layer |
| **HCP** | Haut-Commissariat au Plan (Morocco's statistics institute) |
| **MCLP** | Maximal covering location problem |
| **OSM** | OpenStreetMap |
| **p-median** | Facility location model that minimises population-weighted travel time |
| **PMTiles** | Single-file tile archive for maps |
| **RAI** | Rural Access Index |
| **RGPH** | Recensement général de la population et de l'habitat |
| **TTH / TTA** | Tanger-Tétouan-Al Hoceima region |
| **VRP** | Vehicle routing problem |
| **WDPA** | World Database on Protected Areas |
| **WSF** | World Settlement Footprint |

---

## Appendix D — Sources

**Confirmed in `../data.md` (accessed 2026-11-18):**

- HCP RGPH 2024 indicators (commune): https://www.hcp.ma/file/242671/
- HCP economic establishments 2023/2024: https://www.hcp.ma/file/242672/
- HCP douar population and households, TTH: https://www.hcp.ma/region-tanger/attachment/2814273/
- HCP regional note RGPH 2024 (PDF): https://m.hcp.ma/file/244113
- RGPH 2024 platform and API: https://resultats2024.rgphapps.ma
- HDX COD-AB Morocco: https://data.humdata.org/dataset/cod-ab-mar
- GADM 4.1: https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_MAR_4.json.zip
- geoBoundaries: https://www.geoboundaries.org
- OSM Morocco (Geofabrik): https://download.geofabrik.de/africa/morocco-latest.osm.pbf
- Ookla Open Data: https://ookla-open-data.s3.amazonaws.com
- OpenCellID: https://opencellid.org
- ANRT ICT survey: https://www.anrt.ma/observatoires/enquete-annuelle-marche-des-tic
- Giga: https://maps.giga.global
- Copernicus DEM GLO-30: https://copernicus-dem-30m.s3.amazonaws.com
- WorldPop R2025A 100 m: https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2024/MAR/v1/100m/constrained/mar_pop_2024_CN_100m_R2025A_v1.tif
- GHSL: https://human-settlement.emergency.copernicus.eu/download.php
- Meta HRSL: `s3://dataforgood-fb-data/hrsl-cogs/`
- Kontur Population: https://geodata-eu-central-1-kontur-public.s3.amazonaws.com/kontur_datasets/kontur_population_MA_20220630.gpkg.gz
- Google Open Buildings: https://sites.research.google/gr/open-buildings/ (does not cover TTH)

**Verified during this review (November 2026):**

- Morocco Open Data — Health group: https://data.gov.ma/data/fr/group/sante
- MSPS hospital list 2025: https://data.gov.ma/data/fr/dataset/la-liste-des-hopitaux
- MSPS primary health establishments 2025: https://data.gov.ma/data/fr/dataset/repartition-des-etablissements-de-soins-de-sante-primaire-par-categorie-2020
- Morocco Open Data — Education group: https://data.gov.ma/data/fr/group/education
- MENPS primary schools, July 2026: https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-primaire
- MENPS collèges: https://data.gov.ma/data/fr/dataset/liste-de-etablissements-publics-collegial
- MENPS qualifiant: https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-qualifiants
- Healthsites Morocco (HDX): https://data.humdata.org/dataset/morocco-healthsites
- HOT health facilities Morocco: https://data.humdata.org/dataset/hotosm_mar_health_facilities
- HOT education facilities Morocco: https://data.humdata.org/dataset/hotosm_mar_education_facilities
- Overture Maps buildings: https://docs.overturemaps.org/guides/buildings/
- Microsoft GlobalMLBuildingFootprints: https://planetarycomputer.microsoft.com/dataset/ms-buildings
- World Settlement Footprint 2019: https://geoservice.dlr.de/web/datasets/wsf
- Giga school mapping methodology: https://giga.global/improving-school-location-accuracy-for-connectivity-gigas-validation-approach/

**Likely sources to verify before use:**

- ESA WorldCover: https://esa-worldcover.org
- CHIRPS: https://www.chc.ucsb.edu/data/chirps
- HydroSHEDS: https://www.hydrosheds.org
- WDPA / Protected Planet: https://www.protectedplanet.net
- JRC Global Flood Hazard: https://data.jrc.ec.europa.eu
- MODIS snow cover MOD10A2: https://nsidc.org/data/mod10a2
- ERA5-Land: https://cds.climate.copernicus.eu
- NASA POWER: https://power.larc.nasa.gov
- Overture transportation: https://docs.overturemaps.org
- Dynamic World: https://dynamicworld.app
- SRTM: https://www.earthdata.nasa.gov
- ALOS AW3D30: https://www.eorc.jaxa.jp/ALOS/en/dataset/aw3d30/aw3d30_e.htm

**Still to request:**

- Facility capacity (staff, beds, consultations) by facility, from the Ministry or the regional directorate.
- School map and transport/boarding data from the AREF.
- Planned investments for 2027–2030, for backtesting.
- Local winter road closures and track conditions.
- Land tenure and construction cost data for candidate sites.
- 20–40 field validation contacts.

---

*End of document. This is a design note, not a commitment. The next step is to close the ten decisions in Section 14, then build Tier 0 on one pilot province.*

