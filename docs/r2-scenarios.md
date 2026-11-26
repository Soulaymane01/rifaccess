# R2 — Investment scenarios (Chefchaouen)

**Status:** done — matrix received 2026-11-24; primary demand clarified 2026-11-25.
**Primary demand:** all 792 douars (`demand_confidence = all`). High-confidence-only is a sensitivity; see `sensitivity.md`.
**Data:** 523 candidate sites, 792 douars, 480 eligible after constraints (456 new after the 1 km existing-centre exclusion), one site per commune.
**Cost assumption:** **4 M MAD per health centre [ASSUMPTION]**. No staffing/capacity or legal land-tenure layer; JRC flood and protected areas are applied, forest/river are proxies.
**Validation:** desk only. The matrix is validated against the Stage 05 network, not against field observations.

---

## 1. Matrix validation

| Check | Result |
|---|---|
| Rows | **414,216** (523 sites × 792 douars) |
| Columns | `site_id, douar_code, time_winter_min, time_summer_min` |
| Missing values | **0** |
| Site IDs matching the candidate table | **523 / 523** |
| Douar codes matching the demand table | **792 / 792** |
| Metadata validation gate vs Stage 05 | **median 0.0024 min / max 0.005 min** on 164 health centres |
| Road graph | 375,832 directed edges (187,916 undirected), 172,570 gateways |
| Matrix job elapsed | 203.9 s |

The matrix is **decision-grade for the pilot**: it uses the Stage 05 anisotropic walk + road Dijkstra, not Euclidean distance. It is not field truth.

---

## 2. Optimizer setup

- **Demand:** all **792 douars** (population × (1 + 0.5 × vulnerability percentile), uncovered only). Primary plans carry `demand_confidence = all`; high-confidence-only is a sensitivity, not the primary case.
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
| 60 min | 84.84% | **52,980** |
| 90 min | 94.68% | 18,600 |
| 120 min | 98.33% | 5,832 |

At 90 and 120 minutes, Chefchaouen is close to saturated: the best plans add less than 1.5 pp. **The 60-minute threshold is where a new facility changes the picture.** It is also the threshold that matters for the “within one hour of care” policy.

---

### Constraint policy

Protected areas and the JRC 100-year flood zone are **hard exclusions** for new
construction. Forest, river proximity and the 500-year flood are **flags**; the
selected sites pass the hard constraints; 16 carry a near-river warning flag.
The full flags travel in
`r2_sites.csv` for audit.

## 4. 60-minute scenarios

| Plan | Coverage before | After | Gain | People reached | MAD / person | Equity group before | After | Newly covered |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Efficient 4M | 84.84% | 86.29% | +1.45 pp | 5,063 | 790 | 24.04% | 24.04% | 0 |
| Balanced 4M | 84.84% | 85.20% | +0.36 pp | 1,268 | 3,155 | 24.04% | 28.06% | 534 |
| Equity-first 4M | 84.84% | 85.17% | +0.32 pp | 1,129 | 3,543 | 24.04% | 31.45% | 985 |
| **Efficient 8M** | 84.84% | **87.26%** | **+2.41 pp** | **8,440** | **948** | 24.04% | 24.04% | **0** |
| **Balanced 8M** | 84.84% | **86.61%** | **+1.77 pp** | **6,192** | **1,292** | 24.04% | **31.45%** | **985** |
| **Equity-first 8M** | 84.84% | **85.53%** | **+0.69 pp** | **2,397** | **3,338** | 24.04% | **35.46%** | **1,519** |
| Efficient 12M | 84.84% | 87.62% | +2.78 pp | 9,708 | 1,236 | 24.04% | 28.06% | 534 |
| Balanced 12M | 84.84% | 87.58% | +2.74 pp | 9,569 | 1,254 | 24.04% | 31.45% | 985 |
| Equity-first 12M | 84.84% | 85.58% | +0.73 pp | 2,562 | 4,684 | 24.04% | 36.71% | 1,684 |

---

### High-confidence-only sensitivity

Using only the 454 high-confidence douars raises the 60-min baseline to
**89.98%**, but removes **135,901 people (39%)** and hides the most isolated
villages. At 8M/60, efficient reaches +2.96 pp / 6,331 people; balanced is
identical; equity-first reaches +0.79 pp / 1,677 people (799 vulnerable). The
**equity-first site pair is unchanged** (Tizgane, Bni Smih); the efficient and
balanced sites move. All-demand remains primary; see `sensitivity.md`.

## 5. The 8M MAD trade-off

| Plan | Sites | What it buys | Who it leaves behind |
|---|---|---|---|
| **Efficient** | Mansoura, Ouaouzgane | +8,440 people, 948 MAD/person | Equity-group coverage stays at **24.04%** |
| **Balanced** | Mansoura, Tizgane | +6,192 people; equity-group coverage **31.45%** (+985 people) | 1,292 MAD/person |
| **Equity-first** | Tizgane, Bni Smih | equity-group coverage **35.46%** (+1,519 people) | Only 2,397 people reached; 3,338 MAD/person |

This is the demo story: **the cheapest coverage is not the fairest coverage.** The balanced plan gives up 0.64 pp of total coverage to cover 985 more equity-group people. The equity-first plan gives up 1.72 pp to cover 1,519.

---

## 6. Even 12M does not close the gap

| Plan | People reached | Still beyond 60 min |
|---|---:|---:|
| Efficient 12M | 9,708 | **43,272** |
| Balanced 12M | 9,569 | 43,411 |
| Equity-first 12M | 2,562 | 50,418 |

The 60-minute gap is **52,980 people**. Three health centres at 4M MAD each reach at most ~9,700 of them. R2 is a **prioritisation tool**, not a universal coverage machine; closing the whole gap needs a mix of facilities, upgrading existing ones, mobile services or transport.

---

## 7. Selected sites (8M / 60 min)

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0389 | Mansoura | −4.9072 | 34.8562 |
| Efficient | M2-0502 | Ouaouzgane | −4.6254 | 34.9865 |
| Balanced | M2-0389 | Mansoura | −4.9072 | 34.8562 |
| Balanced | M2-0462 | Tizgane | −5.0292 | 35.3681 |
| Equity-first | M2-0462 | Tizgane | −5.0292 | 35.3681 |
| Equity-first | M2-0483 | Bni Smih | −4.7591 | 35.0929 |

The selected sites pass the **feasibility filters** (slope ≤15%, road ≤2 km, population within 5 km ≥1,000) and the one-site-per-commune rule. The M2 presence score is not used as a gate; it is a historical feasibility prior.

---

## 8. What this changes

1. **Headline:** use **60 min** as the binding threshold; 90/120 are near saturation.
2. **Equity:** show the efficient / balanced / equity-first trade-off, not a single plan.
3. **Budget:** 8M MAD is a useful demo budget; 12M shows the ceiling.
4. **M2:** report it as a descriptive presence prior, not an optimality score. The candidate feasibility filters and the coverage optimizer do the decision work.
5. **Sensitivity:** the trade-off direction is robust; the coordinates are not. See `sensitivity.md`.
6. **Equity definition:** the adopted group is **vulnerability ∩ EARI** (38 douars / 13,295 people), not the vulnerability quintile alone. Coverage percentages in the tables refer to that group.
7. **Next:** capacity constraints (needs data), road upgrades, dashboard integration, and the final report/pitch.

---

## 9. Caveats

- Cost per health centre is an **assumption**; no staffing, equipment or recurrent costs.
- No capacity constraint (a health centre is treated as covering all demand within 60 min).
- Protected areas and JRC 100/500-year flood are included; legal forest domain and land tenure are not.
- One site per commune; 1 km candidate grid.
- Matrix validated against Stage 05, not against field observations.
- Desk validation only; no field verification.

---

## 10. Files

| File | Content |
|---|---|
| `output/tables/r2_plans.csv` | 27 scenarios: 3 budgets × 3 thresholds × 3 plans |
| `output/tables/r2_sites.csv` | Selected sites per plan |
| `output/maps/r2_plans.png` | Balanced 8M / 60 min: covered vs still beyond |
| `data/interim/chefchaouen_site_douar_times.parquet` | Matrix (git-ignored) |
| `data/interim/chefchaouen_road_edges.parquet` | Graph edges (git-ignored) |
| `data/interim/chefchaouen_site_douar_times_metadata.json` | Matrix validation metadata |
