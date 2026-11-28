# M2 — site suitability and placement (Chefchaouen)

**Status:** candidate sites and suitability **done**; matrix received and R2 scenarios **done** (see `r2-scenarios.md`).

---

## 1. Candidate sites

| Step | Result |
|---|---|
| 1 km grid inside Chefchaouen | **3,881** cells |
| Slope ≤ 15% | filter |
| Distance to a drivable road ≤ 2 km | filter |
| Population within 5 km ≥ 1,000 | filter |
| **Feasible candidate sites** | **511** |
| Excluded: protected area / JRC 100-year flood | 20 / 17 |
| **Eligible for R2** | **474** (457 also new) |

The candidate table includes elevation, slope, distance to road, distance to
paved road, population within 5/10/15 km, distance to the nearest douar,
distance to the nearest existing health centre, commune, and a
`near_existing_health` flag. Stage 05c adds protected-area, forest, river and
JRC flood flags plus `eligible_for_r2` and `constraint_status`.

Protected area and the 100-year flood are **excluded** for R2; forest, river
proximity and 500-year flood are flags. Legal forest domain and land tenure are
still not modelled.

Files:

- `data/interim/candidate_sites_chefchaouen.parquet`
- `output/maps/m2_candidate_sites.png` + `.svg`

---

## 2. M2 suitability model

A presence model on existing health centres:

| Item | Value |
|---|---|
| Positives | **33** located health centres in Chefchaouen |
| Pseudo-absences | **320** feasible sites > 2 km from any health centre |
| Features | terrain, road distance, population context, distance to douar/commune centroid |
| Excluded | distance to nearest existing health centre (leakage) |
| Spatial CV | StratifiedGroupKFold by commune, 5 folds |
| **Spatial AUC / AP** | **0.934 / 0.650** |
| Random CV (contrast) | 0.975 / 0.855 |

Top features: distance to paved road, distance to commune centroid, distance to
road, slope, distance to the nearest douar, population within 10 km.

**Caveat:** existing health centres were not placed by an optimizer. The model
learns **historical feasibility**, not optimality. It is a prior for the
optimizer, not the final answer. The top-suitability sites cluster near existing
facilities; the optimizer's coverage objective is what moves the choice toward
unserved douars.

Files:

- `models/m2_site_suitability/CARD.md`
- `models/m2_site_suitability/metrics.json`
- `output/tables/m2_suitability_cv.csv`
- `output/tables/m2_suitability_sites.csv`
- `output/maps/m2_suitability.png` + `.svg`

---

## 3. Optimizer (R2)

The optimizer is implemented in `pipelines/11_optimize.py` and
`src/rifaccess/optimize.py`:

- **MCLP**: maximise weighted population covered within a time threshold.
- **Demand**: the **580 located douars** (`demand_confidence = all`); high-confidence-only is a sensitivity (`--confidence high`). The 212 unlocated douars cannot be routed and are excluded from the optimisation.
- **Budget**: 4 / 8 / 12 M MAD (cost per health centre = 4 M MAD **[ASSUMPTION]**).
- **Thresholds**: 60 / 90 / 120 min winter health-centre time.
- **Equity**: vulnerability ∩ EARI; balanced plan requires 50% of the maximum achievable equity coverage,
  equity-first maximises it subject to a total-coverage floor.
- **Three plans**: efficient, balanced, equity-first.

**Matrix regenerated 2026-11-28:** **511 × 580 = 296,380** rows, no missing;
validation gate **0.0023 min** median difference vs Stage 05 (max 0.005 min).
The R2 scenarios are in `r2-scenarios.md`.

---

## 4. What R2 outputs

- `output/tables/r2_plans.csv` — 27 scenarios: coverage before/after, people reached,
  cost per person, most-vulnerable coverage, selected sites.
- `output/tables/r2_sites.csv` — selected site details.
- `output/maps/r2_plans.png` + `.svg` — balanced 8M / 60 min: selected sites
  and covered/uncovered douars.

---

## 5. Limits

- Protected areas and the JRC 100-year flood are excluded for R2; forest,
  river proximity and the 500-year flood are flags. Legal land/forest tenure is
  not modelled.
- Facility cost is an assumption, not a tender price.
- The suitability model is a feasibility prior, not an optimality label.
- No field verification; desk validation only.
- 212 pilot douars have no coordinates and are outside the matrix; they are
  reported separately in the handoff.
