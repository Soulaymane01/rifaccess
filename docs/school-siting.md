# School siting — primary schools (Chefchaouen)

**Status:** done 2026-11-26 (official MENPS schools, HCP 7–12 demand, school EARI).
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

What did change is the **destination inventory**: the official MENPS list has
**151 primary schools** in Chefchaouen, not the 99 HOT/OSM points. School access
had to be rerun with the official schools.

---

## 2. Demand and baseline

HCP publishes the **7–12 population by commune**. The census note states that
this cohort corresponds to ages 6–11 at the reference date. We allocate the
commune total to douars in proportion to each douar's under-15 population; HCP
does not publish a douar-level 7–12 count. This replaces the earlier under-15
proxy.

- 27 rural communes with douars;
- **47,210 children** in the 7–12 cohort (commune sums are exact HCP totals);
- 164 douars still have their under-15 share imputed for the allocation only;
- 6–11 enrollment in Chefchaouen: **95.6%** (HCP 2023/24).

Official school access, winter, same two-leg engine:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 12,727 | 27.0% | 34,483 |
| **30 min** | **27,678** | **58.6%** | **19,532** |
| 45 min | 36,975 | 78.3% | 10,235 |

**This is a material correction in two steps.** The 151 official schools raised
the 30-min baseline from the old 99-OSM **42.5%** to **58.6%**. The HCP 7–12
cohort then cut the absolute gap from 43,842 to **19,532 children** while
keeping the same coverage share. The school gap remains large at a stricter
threshold than health.

The official school access table carries the nearest-school ID/name. The
geocoding metadata reports these confidence counts, but the access table does
not yet carry a per-douar confidence flag:

- 132 high-confidence school locations;
- 8 medium;
- 11 low (commune centre or low-confidence douar);
- 111 douars have a low-confidence nearest school;
- 27 douars have their nearest school outside the province (border effect).

Treat the 111 low-confidence nearest-school times as uncertain.

---

## 3. Candidate sites

| Step | Result |
|---|---:|
| Feasible health-era candidate sites (1 km grid, slope, road, population) | 523 |
| Within 1 km of an official primary school (excluded) | 50 |
| New school candidate sites | 473 |
| Excluded by protected area / 100-year flood | 38 |
| **Eligible school sites** | **435** |

The 1 km grid is a settlement-accessibility grid, not a health-specific one;
reusing it is a stated modelling choice. The M2 score is **descriptive, not a
gate** — it is near zero for most unbuilt sites by construction.

Constraints come from Stage 05c:

- **Parc National de Talassemtane** → hard exclude;
- **JRC 100-year flood depth > 0** → hard exclude;
- **forest (OSM land-cover proxy)** → flag;
- **within 100 m of an OSM river** → flag (not a flood zone);
- **JRC 500-year flood only** → flag (unless policy changes).

---

## 4. M2 — school presence model

| Item | Value |
|---|---:|
| Official primary schools (positives) | **151** |
| Pseudo-absences (>2 km from a school) | **320** |
| Features | terrain, road/paved-road distance, population context, douar/commune distance |
| Spatial CV (GroupKFold by commune) | **AUC 0.951 / AP 0.934** |

Top drivers: slope, distance to paved road, population within 10 km, road
distance, population within 15 km, distance to the nearest douar.

**Caveat:** schools were not placed by an optimizer; the model learns
historical feasibility, not optimality. The coverage optimizer makes the choice.

### 4.1 External desk check — weak

`pipelines/16_school_validation.py` compares the routed official-school time
with HCP's self-reported average distance to the nearest primary school:

| Group | n | Spearman | Pearson |
|---|---:|---:|---:|
| All | 628 | **0.081** | 0.013 |
| High-confidence douars | 372 | **0.059** | 0.046 |
| Medium-confidence douars | 94 | 0.310 | 0.221 |
| Low-confidence douars | 162 | −0.028 | −0.061 |

The correlation is weak. HCP distance (self-reported, village average) and the
routed winter time are different quantities, so this does not prove the times
are wrong, but it does mean **school access is not externally validated**. Treat
the school times as a desk estimate, not a measurement. Output:
`output/tables/school_access_validation.csv`.

---

## 5. School EARI and scenarios

### 5.1 School EARI

The health EARI cannot simply be reused for schools: its seasonal and capacity
layers are health-specific. School siting therefore uses a **school EARI**:

```
school_access_core = clip(
    primary-school access deficit
    + 0.20 × school seasonal penalty,
    0, 1
)
school_EARI = 100 × school_access_core × (1 + 0.5 × primary-age need) / 1.5
```

- **Access deficit:** primary-school winter time beyond 30 min, normalised by 30.
- **Seasonal penalty:** winter − summer primary-school time, normalised by 30.
- **Primary-age need:** percentile of the HCP 7–12 share of population.
- **Capacity is omitted:** the MENPS file has no classrooms, teachers or students.
  A capacity layer is a future step, not a silent assumption.

The school equity group is **high primary-age need ∩ high school EARI**:
**40 douars / 2,216 children**. All 40 are beyond 30 min at baseline, by
construction (a high school EARI means a high access deficit). This is a sharper
group than the generic vulnerability quintile.

### 5.2 Scenarios

- Budgets: **2 / 4 / 6 M MAD** → 1 / 2 / 3 schools at **2 M MAD per school
  [ASSUMPTION]**.
- Thresholds: 15 / **30** / 45 min winter.
- Objectives: efficient, balanced, equity-first.
- Equity group: **primary-age need ∩ school EARI** (40 douars / 2,216 children).
- One school per commune.
- Demand confidence: all 792 douars (`demand_confidence = all`).
- **Balanced** = midpoint of the equity coverage achieved by the efficient and
  equity-first portfolios.

### 30-minute results

| Budget | Plan | Gain | Children reached | MAD/child | Equity children newly covered | Equity after |
|---:|---|---:|---:|---:|---:|---:|
| 2M | Efficient | **+1.24 pp** | **583** | 3,429 | 0 | 0.00% |
| 2M | Balanced | +0.68 pp | 323 | 6,188 | 98 | 4.44% |
| 2M | Equity-first | +0.68 pp | 323 | 6,188 | **98** | **4.44%** |
| 4M | Efficient | **+2.62 pp** | **1,235** | 3,238 | 0 | 0.00% |
| 4M | Balanced | +1.92 pp | 906 | 4,413 | 98 | 4.44% |
| 4M | Equity-first | +0.86 pp | 404 | 9,900 | **179** | **8.08%** |
| 6M | Efficient | **+3.54 pp** | **1,672** | 3,589 | 0 | 0.00% |
| 6M | Balanced | +3.30 pp | 1,559 | 3,850 | 98 | 4.44% |
| 6M | Equity-first | +2.09 pp | 987 | 6,077 | **179** | **8.08%** |

At **2M** there is only one school, so balanced and equity-first coincide. At
4M and 6M the midpoint rule produces a genuine middle plan.

### Selected sites at 4M / 30 min

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0069 | Bab Taza | −5.1872 | 35.1039 |
| Efficient | M2-0385 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0385 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0488 | M'tioua | −4.5295 | 35.1320 |
| Equity-first | M2-0111 | Bab Taza | −5.2503 | 35.0036 |
| Equity-first | M2-0488 | M'tioua | −4.5295 | 35.1320 |

The communes repeat across plans; **within** a plan each commune appears once.
All selected sites pass the hard constraints. Eight school sites carry a
near-river warning (`constraint_status = flagged_near_river_100m`).

---

## 6. What the school case adds

1. **Official inventory matters.** 151 official schools vs 99 HOT/OSM points
   raised the 30-min baseline from 42.5% to 58.6% on the HCP 7–12 cohort. Using the old baseline with
   the new sites would have been inconsistent.
2. **A sharper equity group.** School EARI targets 40 douars / 2,216 children,
   all beyond 30 min at baseline. The generic vulnerability quintile is mostly
   already covered.
3. **A real but smaller trade-off.** At 4M, efficient reaches 329 more children
   than balanced, but 98 fewer equity children; equity-first gives up another
   502 children (vs balanced) for 81 more equity children.
4. **Diminishing returns.** Even 6M efficient leaves **17,861 children**
   beyond 30 min. New schools alone cannot close the gap; existing-school
   upgrades, transport and mobile provision are part of the mix.
5. **Constraints matter.** 38 of the 473 new sites are excluded by the national
   park or the 100-year flood zone.

---

## 7. Limits

- The HCP 7–12 cohort is allocated to douars by under-15 share; HCP does not
  publish a douar-level 7–12 count. 164 douars have an imputed under-15 share.
- The 30-min baseline is **58.6%** of the 7–12 cohort; **19,532** children are
  beyond. The old under-15 demand is not directly comparable.
- Official school coordinates: 132 high, 8 medium, 11 low confidence; 111 douars
  have a low-confidence nearest school. Times for those douars are uncertain.
  The access table carries the nearest school ID/name but not a per-douar
  confidence flag; that flag is a handoff minor-version improvement.
- No classroom capacity, teachers or students in the MENPS file. School EARI
  omits capacity.
- Protected area uses the OSM Talassemtane boundary, not WDPA; flood uses JRC
  100/500-year depth. Forest and river proximity are proxies, not legal/flood
  truth.
- Cost is an assumption (2 M MAD capital per school) and the portfolio is
  lumpy around it.
- The matrix is tier-agnostic but its validation gate is health-based. A
  school-specific desk check against HCP self-reported distance is weak
  (Spearman **0.081** overall, **0.059** for high-confidence douars), so school
  travel times are not externally validated. See
  `output/tables/school_access_validation.csv`.
- The official school-access table is validated output, but a fresh Stage 05c
  rerun currently fails its strict graph gate on 4 douars (max 24.77 min); see
  `geo-constraints-schools-capacity.md` §6. The shipped table is unchanged and
  used consistently by this pipeline.
- The M2 score is a presence prior, not an optimality label.
- One school per commune; 1 km candidate grid.
- Desk validation only.

---

## 8. Files

| File | Content |
|---|---|
| `pipelines/14_school_siting.py` | School M2 + school EARI + R2 |
| `pipelines/05c_constraints_and_official_schools.py` | Geo constraints, official schools, school access, capacity |
| `output/tables/school_plans.csv` | 27 scenarios (3 budgets × 3 thresholds × 3 plans) |
| `output/tables/school_sites.csv` | Selected sites per plan, with constraints |
| `output/tables/school_sites_scored.csv` | All sites with school proximity and suitability |
| `output/tables/school_m2_cv.csv` | Spatial CV metrics |
| `output/tables/school_m2_importance.csv` | Feature importance |
| `output/tables/school_access_validation.csv` | Desk check against HCP distance |
| `pipelines/16_school_validation.py` | School-specific desk validation |
| `output/maps/school_siting.png` | Balanced 4M / 30 min |
| `models/school_site_suitability/CARD.md` | Model card |
| `data/interim/douars_access_chefchaouen_official_schools.parquet` | Official school access (git-ignored) |
| `data/interim/primary_schools_official_chefchaouen.csv` | 151 official schools (git-ignored) |
| `data/interim/school_sites_chefchaouen_scored.parquet` | Scored sites (git-ignored) |
