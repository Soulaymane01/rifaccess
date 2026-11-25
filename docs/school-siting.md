# School siting — primary schools (Chefchaouen)

**Status:** done 2026-11-24.
**Branch:** `feat/ml-school-siting`.
**Validation:** desk only — no field visits or interviews.

---

## 1. Why no new matrix is needed

The Stage 05b matrix stores **site ↔ douar travel time**. It does not depend on
the service type: the two-leg walk + road computation is the same whether the
destination is a health centre or a school. Health centres appear only in the
**validation gate** (comparing the matrix engine with Stage 05 health times).

So school siting reuses
`data/interim/chefchaouen_site_douar_times.parquet` directly:
**523 sites × 792 douars = 414,216 rows**, no missing values.

This is a methodological correction to the earlier assumption that a
“school-tier matrix” was required.

---

## 2. Demand and baseline

HCP publishes age structure as **under-15** and **60+**, not primary-age
(6–11). We use the under-15 population as a **proxy for school-age demand**:

- 628 douars have a reported under-15 share;
- 164 are imputed from the commune median, then the province median;
- total: **105,581 children** (30.2% of 349,519 people).

Baseline primary-school access, winter, Stage 05 network:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 13,061 | 12.4% | 92,519 |
| **30 min** | **44,896** | **42.5%** | **60,684** |
| 45 min | 74,987 | 71.0% | 30,594 |

**The school gap is larger than the health gap.** At the policy threshold
(30 min), fewer than half of children are covered; 60,684 are beyond. This is
the strongest case for the tool: the health headline is 60.7% covered at
60 min, the school headline is 42.5% at 30 min.

---

## 3. Candidate sites

| Step | Result |
|---|---:|
| Feasible health-era candidate sites (1 km grid, slope, road, population) | 523 |
| Within 1 km of an existing primary school (excluded) | 27 |
| **New school candidate sites** | **496** |

The 1 km grid is a settlement-accessibility grid, not a health-specific one;
reusing it is a stated modelling choice. The M2 score is **descriptive, not a
gate** — it is near zero for most unbuilt sites by construction.

---

## 4. M2 — school presence model

| Item | Value |
|---|---:|
| Existing primary schools (positives) | **99** |
| Pseudo-absences (>2 km from a school) | **320** |
| Features | terrain, road/paved-road distance, population context, douar/commune distance |
| Spatial CV (GroupKFold by commune) | **AUC 0.953 / AP 0.919** |

Top drivers: slope, distance to paved road, road distance, population within
15 km, population within 10 km, elevation.

**Caveat:** schools were not placed by an optimizer; the model learns
historical feasibility, not optimality. The coverage optimizer makes the choice.

---

## 5. Scenarios

- Budgets: **2 / 4 / 6 M MAD** → 1 / 2 / 3 schools at **2 M MAD per school
  [ASSUMPTION]**.
- Thresholds: 15 / **30** / 45 min winter.
- Objectives: efficient, balanced, equity-first.
- Equity group: under-15 vulnerability quintile, children-weighted (school-specific; health R2 uses vulnerability ∩ EARI).
- One school per commune.
- **Demand confidence:** all 792 douars (`demand_confidence = all`), consistent
  with R2. `--confidence high` is available for a sensitivity; it is not the
  primary case because it removes the most isolated population.
- **Equity:** under-15 vulnerability Q5. Health R2 uses vulnerability ∩ EARI;
  a school-specific resilience index is a future step, not a silent relabel.
- **Balanced** = midpoint of the equity coverage achieved by the efficient and
  equity-first portfolios. A fixed 50% floor is non-binding for schools: the
  efficient portfolio already covers most of the achievable vulnerable
  population.

### 30-minute results

| Budget | Plan | Gain | Children reached | MAD/child | Vulnerable newly covered | Vulnerable after |
|---:|---|---:|---:|---:|---:|---:|
| 2M | Efficient | **+4.22 pp** | **4,452** | 449 | 1,353 | 46.89% |
| 2M | Balanced | +3.61 pp | 3,815 | 524 | 2,000 | 49.77% |
| 2M | Equity-first | +3.61 pp | 3,815 | 524 | **2,000** | **49.77%** |
| 4M | Efficient | **+7.35 pp** | **7,761** | 515 | 2,539 | 52.16% |
| 4M | Balanced | +6.03 pp | 6,365 | 628 | 2,689 | 52.83% |
| 4M | Equity-first | +5.17 pp | 5,463 | 732 | **2,758** | **53.14%** |
| 6M | Efficient | **+9.19 pp** | **9,699** | 619 | 2,757 | 53.13% |
| 6M | Balanced | +8.24 pp | 8,696 | 690 | 3,122 | 54.76% |
| 6M | Equity-first | +6.06 pp | 6,398 | 938 | **3,341** | **55.73%** |

At **2M** there is only one school, so balanced and equity-first coincide. At
4M and 6M the midpoint rule produces a genuine middle plan.

### Selected sites at 4M / 30 min

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0156 | Bni Faghloum | −5.1382 | 34.9065 |
| Efficient | M2-0178 | Bni Salah | −5.0641 | 35.0069 |
| Balanced | M2-0121 | Bni Darkoul | −5.1079 | 35.0062 |
| Balanced | M2-0169 | Bni Salah | −5.0757 | 35.0338 |
| Equity-first | M2-0120 | Bni Darkoul | −5.0869 | 35.0426 |
| Equity-first | M2-0136 | Bni Faghloum | −5.0849 | 34.9615 |

The communes repeat across plans; **within** a plan each commune appears once.

---

## 6. What the school case adds

1. **A larger gap.** 60,684 children beyond 30 min, vs 52,980 people beyond
   60 min for health.
2. **A smoother trade-off.** At 4M, the efficient plan reaches 1,396 more
   children than balanced, but 150 fewer vulnerable children; equity-first
   gives up another 902 children for 69 more vulnerable children. The
   efficiency–equity frontier is less steep than for health.
3. **Diminishing returns.** Even 6M efficient leaves **50,985 children**
   beyond 30 min. New schools alone cannot close the gap; existing-school
   upgrades, transport and mobile provision are part of the mix.
4. **Threshold matters.** At 15 min only 12.4% are covered; at 45 min, 71.0%.
   The 30-min policy line is the meaningful planning target.

---

## 7. Limits

- Under-15 is not primary-age (6–11); it includes 12–14-year-olds.
- 164 douars have imputed age shares.
- No classroom capacity, staffing, land tenure, flood or protected-area
  constraints.
- Cost is an assumption (2 M MAD capital per school) and the portfolio is
  lumpy around it.
- The matrix is tier-agnostic but its validation gate is health-based; it is
  not validated against school trips.
- The M2 score is a presence prior, not an optimality label.
- One school per commune; 1 km candidate grid.
- Desk validation only.

---

## 8. Files

| File | Content |
|---|---|
| `pipelines/14_school_siting.py` | School M2 + R2 pipeline |
| `output/tables/school_plans.csv` | 27 scenarios (3 budgets × 3 thresholds × 3 plans) |
| `output/tables/school_sites.csv` | Selected sites per plan |
| `output/tables/school_sites_scored.csv` | All 523 sites with school proximity and suitability |
| `output/tables/school_m2_cv.csv` | Spatial CV metrics |
| `output/tables/school_m2_importance.csv` | Feature importance |
| `output/maps/school_siting.png` | Balanced 4M / 30 min |
| `models/school_site_suitability/CARD.md` | Model card |
| `data/interim/school_sites_chefchaouen_scored.parquet` | Scored sites (git-ignored) |
