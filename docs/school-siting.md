# School siting — primary schools (Chefchaouen)

**Status:** done 2026-11-28 (official MENPS schools, HCP 7–12 demand, school EARI; zero-fallback revision).
**Validation:** desk only — no field visits or interviews.

---

## 1. Why no new matrix is needed

The Stage 05b matrix stores **site ↔ douar travel time**. It does not depend on
the service type: the two-leg walk + road computation is the same whether the
destination is a health centre or a school. Health centres appear only in the
**validation gate** (comparing the matrix engine with Stage 05 health times).

So school siting reuses
`data/interim/chefchaouen_site_douar_times.parquet` directly:
**511 sites × 580 located douars = 296,380 rows**, no missing values.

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
- **35,809 children in the 580 located douars** used for siting; the 212
  unlocated douars hold the rest and cannot be routed;
- 164 douars still have their under-15 share imputed for the allocation only;
- 6–11 enrollment in Chefchaouen: **95.6%** (HCP 2023/24).

Official school access, winter, same two-leg engine:

| Threshold | Children within | Share | Children beyond |
|---|---:|---:|---:|
| 15 min | 11,780 | 32.9% | 24,029 |
| **30 min** | **22,426** | **62.6%** | **13,383** |
| 45 min | 29,385 | 82.1% | 6,424 |

**This is a material correction in two steps.** The 151 official schools raised
the 30-min baseline from the old 99-OSM estimate to **62.6%** of the located
HCP 7–12 demand. The absolute gap is **13,383 children**. The school gap remains
large at a stricter threshold than health.

The official school access table carries the nearest-school ID/name. The
geocoding metadata reports these confidence counts, but the access table does
not yet carry a per-douar confidence flag:

- 132 high-confidence school locations;
- 10 medium;
- 9 unlocated (no coordinates, blank access);
- 502 douars have a high-confidence nearest school;
- 64 have a medium-confidence nearest school;
- 14 have their nearest school outside the province (border effect).

Treat the 64 medium-confidence nearest-school times and the 14 border cases as
uncertain. The 9 unlocated schools are excluded from the destination set.

---

## 3. Candidate sites

| Step | Result |
|---|---:|
| Feasible health-era candidate sites (1 km grid, slope, road, population) | 511 |
| Within 1 km of an official primary school (excluded) | 51 |
| New school candidate sites | 460 |
| Excluded by protected area / 100-year flood | 32 |
| **Eligible school sites** | **428** |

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
| Official primary schools (positives, located) | **142** of 151 |
| Pseudo-absences (>2 km from a school) | **320** |
| Features | terrain, road/paved-road distance, population context, douar/commune distance |
| Spatial CV (GroupKFold by commune) | **AUC 0.945 / AP 0.929** |

Top drivers: slope, distance to paved road, population within 10 km, road
distance, population within 15 km, distance to the nearest douar.

**Caveat:** schools were not placed by an optimizer; the model learns
historical feasibility, not optimality. The coverage optimizer makes the choice.

### 4.1 External desk check — weak

`pipelines/16_school_validation.py` compares the routed official-school time
with HCP's self-reported average distance to the nearest primary school:

| Group | n | Spearman | Pearson |
|---|---:|---:|---:|
| All located | 466 | **0.114** | 0.080 |
| High-confidence douars | 372 | **0.058** | 0.045 |
| Medium-confidence douars | 94 | 0.307 | 0.224 |
| Nearest official school | 457 | 0.130 | 0.090 |
| Nearest outside-province school | 9 | −0.230 | −0.121 |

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
**35 douars / 1,653 children**. All 35 are beyond 30 min at baseline, by
construction (a high school EARI means a high access deficit). This is a sharper
group than the generic vulnerability quintile.

### 5.2 Scenarios

- Budgets: **2 / 4 / 6 M MAD** → 1 / 2 / 3 schools at **2 M MAD per school
  [ASSUMPTION]**.
- Thresholds: 15 / **30** / 45 min winter.
- Objectives: efficient, balanced, equity-first.
- Equity group: **primary-age need ∩ school EARI** (35 douars / 1,653 children).
- One school per commune.
- Demand confidence: the **580 located douars** (`demand_confidence = all`);
  unlocated douars are outside the matrix.
- **Balanced** = midpoint of the equity coverage achieved by the efficient and
  equity-first portfolios.

### 30-minute results

| Budget | Plan | Gain | Children reached | MAD/child | Equity children newly covered | Equity after |
|---:|---|---:|---:|---:|---:|---:|
| 2M | Efficient | **+1.48 pp** | **530** | 3,774 | 0 | 0.00% |
| 2M | Balanced | +0.63 pp | 226 | 8,848 | 217 | 13.15% |
| 2M | Equity-first | +0.63 pp | 226 | 8,848 | **217** | **13.15%** |
| 4M | Efficient | **+3.04 pp** | **1,088** | 3,678 | 0 | 0.00% |
| 4M | Balanced | +2.11 pp | 756 | 5,291 | 217 | 13.15% |
| 4M | Equity-first | +0.86 pp | 307 | 13,036 | **298** | **18.03%** |
| 6M | Efficient | **+4.08 pp** | **1,462** | 4,105 | 0 | 0.00% |
| 6M | Balanced | +3.67 pp | 1,314 | 4,568 | 217 | 13.15% |
| 6M | Equity-first | +2.34 pp | 837 | 7,170 | **298** | **18.03%** |

At **2M** there is only one school, so balanced and equity-first coincide. At
4M and 6M the midpoint rule produces a genuine middle plan.

### Selected sites at 4M / 30 min

| Plan | Site | Commune | Lon | Lat |
|---|---|---|---|---|
| Efficient | M2-0077 | Bab Taza | −5.1872 | 35.1039 |
| Efficient | M2-0380 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0380 | Mansoura | −4.9840 | 34.8640 |
| Balanced | M2-0481 | M'tioua | −4.5295 | 35.1320 |
| Equity-first | M2-0111 | Bab Taza | −5.2503 | 35.0036 |
| Equity-first | M2-0481 | M'tioua | −4.5295 | 35.1320 |

The communes repeat across plans; **within** a plan each commune appears once.
All selected sites pass the hard constraints. Eight school sites carry a
near-river warning (`constraint_status = flagged_near_river_100m`).

---

## 6. What the school case adds

1. **Official inventory matters.** 151 official schools, 142 with coordinates,
   raise the 30-min baseline to **62.6%** of the located HCP 7–12 cohort. Using
   the old HOT/OSM baseline with the new sites would have been inconsistent.
2. **A sharper equity group.** School EARI targets **35 douars / 1,653 children**,
   all beyond 30 min at baseline. The generic vulnerability quintile is mostly
   already covered.
3. **A real but smaller trade-off.** At 4M, efficient reaches **332 more children**
   than balanced, but 217 fewer equity children; equity-first gives up another
   **449 children** (vs balanced) for 81 more equity children.
4. **Diminishing returns.** Even 6M efficient leaves roughly **11,900 children**
   beyond 30 min. New schools alone cannot close the gap; existing-school
   upgrades, transport and mobile provision are part of the mix.
5. **Constraints matter.** 32 of the 460 new sites are excluded by the national
   park or the 100-year flood zone.

---

## 7. Limits

- The HCP 7–12 cohort is allocated to douars by under-15 share; HCP does not
  publish a douar-level 7–12 count. 164 douars have an imputed under-15 share.
- The 30-min baseline is **62.6%** of the located 7–12 cohort; **13,383**
  children are beyond. The 212 unlocated douars hold 11,401 children who cannot
  be routed and are not in this denominator.
- Official school coordinates: 132 high, 10 medium, 9 unlocated; 64 douars have
  a medium-confidence nearest school and 14 have an outside-province school.
  Times for those douars are uncertain. The access table carries the nearest
  school ID/name but not a per-douar confidence flag; that flag is a handoff
  minor-version improvement.
- No classroom capacity, teachers or students in the MENPS file. School EARI
  omits capacity.
- Protected area uses the OSM Talassemtane boundary, not WDPA; flood uses JRC
  100/500-year depth. Forest and river proximity are proxies, not legal/flood
  truth.
- Cost is an assumption (2 M MAD capital per school) and the portfolio is
  lumpy around it.
- The matrix is tier-agnostic but its validation gate is health-based. A
  school-specific desk check against HCP self-reported distance is weak
  (Spearman **0.114** overall, **0.058** for high-confidence douars), so school
  travel times are not externally validated. See
  `output/tables/school_access_validation.csv`.
- The official school-access table was rebuilt in the 2026-11 revision and its
  Stage 05 graph gate passes at **0.0023 min** median difference (max 0.005).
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
| `output/maps/school_siting.png` + `.svg` | Balanced 4M / 30 min |
| `models/school_site_suitability/CARD.md` | Model card |
| `data/interim/douars_access_chefchaouen_official_schools.parquet` | Official school access (git-ignored) |
| `data/interim/primary_schools_official_chefchaouen.csv` | 151 official schools (git-ignored) |
| `data/interim/school_sites_chefchaouen_scored.parquet` | Scored sites (git-ignored) |
