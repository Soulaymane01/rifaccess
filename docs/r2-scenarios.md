# R2 — Investment scenarios (Chefchaouen)

**Status:** done — matrix regenerated 2026-11-28 on the zero-fallback grid.
**Primary demand:** the **580 located douars** (`demand_confidence = all`).
High-confidence-only is a sensitivity; see `sensitivity.md`.
**Data:** **511 candidate sites**, **580 located douars**, **474 eligible** after
constraints (**457 also new**; 493 sites are new in total, 18 are within 1 km
of an existing centre), one site per commune. The 212 unlocated douars are outside the matrix.
**Cost assumption:** **4 M MAD per health centre [ASSUMPTION]**. No staffing/capacity or legal land-tenure layer; JRC flood and protected areas are applied, forest/river are proxies.
**Validation:** desk only. The matrix is validated against the Stage 05 network, not against field observations.

---

## 1. Matrix validation

| Check | Result |
|---|---|
| Rows | **296,380** (511 sites × 580 located douars) |
| Columns | `site_id, douar_code, time_winter_min, time_summer_min` |
| Missing values | **0** |
| Site IDs matching the candidate table | **511 / 511** |
| Douar codes matching the demand table | **580 / 580** |
| Metadata validation gate vs Stage 05 | **median 0.0023 min / max 0.005 min** on 91 health centres |
| Road graph | 375,832 directed edges (187,916 undirected), 172,570 gateways |
| Matrix job elapsed | 67.6 s |

The matrix is **decision-grade for the pilot**: it uses the Stage 05 anisotropic walk + road Dijkstra, not Euclidean distance. It is not field truth.

---

## 2. Optimizer setup

- **Demand:** the **580 located douars** (population × (1 + 0.5 × vulnerability percentile), uncovered only). Primary plans carry `demand_confidence = all`; high-confidence-only is a sensitivity, not the primary case. Unlocated douars cannot be routed and are excluded.
- **Equity group:** **vulnerability ∩ EARI** (high vulnerability *and* high Effective Access & Resilience Index); coverage measured within that group. The old top-vulnerability quintile is a sensitivity.
- **Plans:**
  - **Efficient:** maximise incremental coverage.
  - **Balanced:** maximise coverage subject to 50% of the maximum achievable equity coverage.
  - **Equity-first:** maximise equity coverage, with total coverage as a tie-breaker.
- **Budgets:** 4 / 8 / 12 M MAD.
- **Thresholds:** 60 / 90 / 120 min winter health-centre time.
- **One site per commune.**
- **M2 score:** kept as a descriptive prior, **not** a filter. It is near zero for most unbuilt sites; coverage drives the choice.

---

## 3. The binding threshold is 60 minutes

| Threshold | Coverage before | Population beyond |
|---|---:|---:|
| 60 min | 85.39% | **38,534** |
| 90 min | 97.31% | 7,087 |
| 120 min | 99.09% | 2,388 |

At 90 and 120 minutes, Chefchaouen is close to saturated: the best plans add less than 1.5 pp. **The 60-minute threshold is where a new facility changes the picture.** It is also the threshold that matters for the “within one hour of care” policy.

---

### Constraint policy

Protected areas and the JRC 100-year flood zone are **hard exclusions** for new
construction. Forest, river proximity and the 500-year flood are **flags**; the
selected sites pass the hard constraints; 17 selected-site rows carry a
near-river warning flag.
The full flags travel in
`r2_sites.csv` for audit.

## 4. 60-minute scenarios

| Plan | Coverage before | After | Gain | People reached | MAD / person | Equity group before | After | Newly covered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Efficient 4M | 85.39% | 87.48% | +2.08 pp | 5,497 | 728 | 29.88% | 29.88% | 0 |
| Balanced 4M | 85.39% | 86.80% | +1.40 pp | 3,701 | 1,081 | 29.88% | 39.45% | 928 |
| Equity-first 4M | 85.39% | 86.80% | +1.40 pp | 3,701 | 1,081 | 29.88% | 39.45% | 928 |
| **Efficient 8M** | 85.39% | **88.88%** | **+3.49 pp** | **9,198** | **870** | 29.88% | 39.45% | **928** |
| **Balanced 8M** | 85.39% | **88.88%** | **+3.49 pp** | **9,198** | **870** | 29.88% | **39.45%** | **928** |
| **Equity-first 8M** | 85.39% | **87.28%** | **+1.88 pp** | **4,969** | **1,610** | 29.88% | **44.95%** | **1,462** |
| Efficient 12M | 85.39% | 90.35% | +4.96 pp | 13,087 | 917 | 29.88% | 39.45% | 928 |
| Balanced 12M | 85.39% | 90.35% | +4.96 pp | 13,087 | 917 | 29.88% | 39.45% | 928 |
| Equity-first 12M | 85.39% | 87.43% | +2.04 pp | 5,378 | 2,231 | 29.88% | 47.68% | 1,727 |

---

### High-confidence-only sensitivity

Using only the 454 high-confidence douars raises the 60-min baseline to
**87.22%**, but removes the medium-confidence population and hides part of the
gap. At 8M/60, efficient reaches +3.75 pp / 8,012 people; balanced is identical;
equity-first reaches +1.86 pp / 3,983 people (1,077 equity-group people). The
efficient/balanced pair is Mansoura + Bni Mansour; equity-first is Bni Smih +
Bni Mansour. All-located demand remains primary; see `sensitivity.md`.

## 5. The 8M MAD trade-off

| Plan | Sites | What it buys | Who it leaves behind |
|---|---|---|---|
| **Efficient** | Mansoura, Bni Mansour | +9,198 people, 870 MAD/person | Equity-group coverage rises to **39.45%** (+928 people) |
| **Balanced** | Mansoura, Bni Mansour | +9,198 people, 870 MAD/person | Same as efficient at this budget; the 50% floor does not bind |
| **Equity-first** | Bni Smih, Bni Mansour | equity-group coverage **44.95%** (+1,462 people) | Only 4,969 people reached; 1,610 MAD/person |

This is the demo story: **the cheapest coverage is not the fairest coverage.**
Balanced and efficient coincide at 8M because the 50% equity floor is already
met; equity-first gives up **1.61 pp** of total coverage to cover **534 more
equity-group people**.

---

## 6. Even 12M does not close the gap

| Plan | People reached | Still beyond 60 min |
|---|---:|---:|
| Efficient 12M | 13,087 | **25,447** |
| Balanced 12M | 13,087 | 25,447 |
| Equity-first 12M | 5,378 | 33,156 |

The 60-minute gap before any new site is **38,534 people**. Three health centres
at 4M MAD each reach at most ~13,100 of them. R2 is a **prioritisation tool**, not a universal coverage machine; closing the whole gap needs a mix of facilities, upgrading existing ones, mobile services or transport.

---

## 7. Selected sites (8M / 60 min)

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0380 | Mansoura | −4.9840 | 34.8640 |
| Efficient | M2-0499 | Bni Mansour | −4.8924 | 35.1630 |
| Balanced | M2-0380 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0499 | Bni Mansour | −4.8924 | 35.1630 |
| Equity-first | M2-0470 | Bni Smih | −4.7591 | 35.0929 |
| Equity-first | M2-0499 | Bni Mansour | −4.8924 | 35.1630 |

The selected sites pass the **feasibility filters** (slope ≤15%, road ≤2 km, population within 5 km ≥1,000) and the one-site-per-commune rule. The M2 presence score is not used as a gate; it is a historical feasibility prior.

---

## 8. What this changes

1. **Headline:** use **60 min** as the binding threshold; 90/120 are near saturation.
2. **Equity:** show the efficient / balanced / equity-first trade-off, not a single plan.
3. **Budget:** 8M MAD is a useful demo budget; 12M shows the ceiling.
4. **M2:** report it as a descriptive presence prior, not an optimality score. The candidate feasibility filters and the coverage optimizer do the decision work.
5. **Sensitivity:** the trade-off direction is robust; the coordinates are not. See `sensitivity.md`.
6. **Equity definition:** the adopted group is **vulnerability ∩ EARI** (29 douars / 9,697 people), not the vulnerability quintile alone. Coverage percentages in the tables refer to that group.
7. **Next:** capacity constraints (needs data), road upgrades, dashboard integration, and the final report/pitch.

---

## 9. Caveats

- Cost per health centre is an **assumption**; no staffing, equipment or recurrent costs.
- No capacity constraint (a health centre is treated as covering all demand within 60 min).
- Protected areas and JRC 100/500-year flood are included; legal forest domain and land tenure are not.
- One site per commune; 1 km candidate grid.
- Matrix validated against Stage 05, not against field observations.
- 212 pilot douars (85,688 people) have no coordinates and are outside the
  matrix and the optimisation.
- Desk validation only; no field verification.

---

## 10. Files

| File | Content |
|---|---|
| `output/tables/r2_plans.csv` | 27 scenarios: 3 budgets × 3 thresholds × 3 plans |
| `output/tables/r2_sites.csv` | Selected sites per plan |
| `output/maps/r2_plans.png` + `.svg` | Balanced 8M / 60 min: covered vs still beyond |
| `data/interim/chefchaouen_site_douar_times.parquet` | Matrix (git-ignored) |
| `data/interim/chefchaouen_road_edges.parquet` | Graph edges (git-ignored) |
| `data/interim/chefchaouen_site_douar_times_metadata.json` | Matrix validation metadata |
