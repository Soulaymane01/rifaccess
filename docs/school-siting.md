# School siting — primary schools (Chefchaouen)

**Status:** done 2026-11-25 (official MENPS schools + school EARI).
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

HCP publishes age structure as **under-15** and **60+**, not primary-age
(6–11). We use the under-15 population as a **proxy for school-age demand**:

- 628 douars have a reported under-15 share;
- 164 are imputed from the commune median, then the province median;
- total: **105,581 children** (30.2% of 349,519 people).

Official school access, winter, same two-leg engine:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 28,465 | 27.0% | 77,116 |
| **30 min** | **61,739** | **58.5%** | **43,842** |
| 45 min | 82,549 | 78.2% | 23,032 |

**This is a material correction.** The old 99-OSM-school baseline gave 42.5%
at 30 min. With the 151 official schools, the baseline is **58.5%**. The school
gap is still large — 43,842 children beyond 30 min — but it is no longer
“larger than health”; it is comparable, at a stricter threshold.

The official school access table also carries the nearest-school ID/name and a
confidence label per douar:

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
school_EARI = 100 × school_access_core × (1 + 0.5 × under-15 need) / 1.5
```

- **Access deficit:** primary-school winter time beyond 30 min, normalised by 30.
- **Seasonal penalty:** winter − summer primary-school time, normalised by 30.
- **Under-15 need:** percentile of the under-15 share (children per capita).
- **Capacity is omitted:** the MENPS file has no classrooms, teachers or students.
  A capacity layer is a future step, not a silent assumption.

The school equity group is **high under-15 need ∩ high school EARI**:
**47 douars / 6,060 children**. All 47 are beyond 30 min at baseline, by
construction (a high school EARI means a high access deficit). This is a sharper
group than the generic vulnerability quintile.

### 5.2 Scenarios

- Budgets: **2 / 4 / 6 M MAD** → 1 / 2 / 3 schools at **2 M MAD per school
  [ASSUMPTION]**.
- Thresholds: 15 / **30** / 45 min winter.
- Objectives: efficient, balanced, equity-first.
- Equity group: **under-15 need ∩ school EARI** (47 douars / 6,060 children).
- One school per commune.
- Demand confidence: all 792 douars (`demand_confidence = all`).
- **Balanced** = midpoint of the equity coverage achieved by the efficient and
  equity-first portfolios.

### 30-minute results

| Budget | Plan | Gain | Children reached | MAD/child | Equity children newly covered | Equity after |
|---:|---|---:|---:|---:|---:|---:|
| 2M | Efficient | **+1.29 pp** | **1,361** | 1,470 | 0 | 0.00% |
| 2M | Balanced | +1.26 pp | 1,328 | 1,506 | 348 | 5.74% |
| 2M | Equity-first | +1.26 pp | 1,328 | 1,506 | **348** | **5.74%** |
| 4M | Efficient | **+2.42 pp** | **2,555** | 1,566 | 0 | 0.00% |
| 4M | Balanced | +2.12 pp | 2,239 | 1,787 | 348 | 5.74% |
| 4M | Equity-first | +1.32 pp | 1,398 | 2,862 | **418** | **6.90%** |
| 6M | Efficient | **+3.38 pp** | **3,568** | 1,682 | 0 | 0.00% |
| 6M | Balanced | +3.25 pp | 3,433 | 1,748 | 348 | 5.74% |
| 6M | Equity-first | +1.38 pp | 1,454 | 4,127 | **474** | **7.82%** |

At **2M** there is only one school, so balanced and equity-first coincide. At
4M and 6M the midpoint rule produces a genuine middle plan.

### Selected sites at 4M / 30 min

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0069 | Bab Taza | −5.1872 | 35.1039 |
| Efficient | M2-0385 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0382 | Mansoura | −5.0157 | 34.8184 |
| Balanced | M2-0401 | Oued Malha | −5.0061 | 34.8727 |
| Equity-first | M2-0382 | Mansoura | −5.0157 | 34.8184 |
| Equity-first | M2-0460 | Tizgane | −5.0737 | 35.3854 |

The communes repeat across plans; **within** a plan each commune appears once.
All selected sites pass the hard constraints. Eight school sites carry a
near-river warning (`constraint_status = flagged_near_river_100m`).

---

## 6. What the school case adds

1. **Official inventory matters.** 151 official schools vs 99 HOT/OSM points
   raised the 30-min baseline from 42.5% to 58.5%. Using the old baseline with
   the new sites would have been inconsistent.
2. **A sharper equity group.** School EARI targets 47 douars / 6,060 children,
   all beyond 30 min at baseline. The generic vulnerability quintile is mostly
   already covered.
3. **A real but smaller trade-off.** At 4M, efficient reaches 316 more children
   than balanced, but 348 fewer equity children; equity-first gives up another
   841 children for 70 more equity children.
4. **Diminishing returns.** Even 6M efficient leaves **40,274 children**
   beyond 30 min. New schools alone cannot close the gap; existing-school
   upgrades, transport and mobile provision are part of the mix.
5. **Constraints matter.** 38 of the 473 new sites are excluded by the national
   park or the 100-year flood zone.

---

## 7. Limits

- Under-15 is not primary-age (6–11); it includes 12–14-year-olds.
- 164 douars have imputed age shares.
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
- The matrix is tier-agnostic but its validation gate is health-based; it is
  not validated against school trips.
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
| `output/maps/school_siting.png` | Balanced 4M / 30 min |
| `models/school_site_suitability/CARD.md` | Model card |
| `data/interim/douars_access_chefchaouen_official_schools.parquet` | Official school access (git-ignored) |
| `data/interim/primary_schools_official_chefchaouen.csv` | 151 official schools (git-ignored) |
| `data/interim/school_sites_chefchaouen_scored.parquet` | Scored sites (git-ignored) |
