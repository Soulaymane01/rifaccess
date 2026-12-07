# Coding plan — historical snapshot (2026-11-24)

> **Historical snapshot.** Some figures below were superseded by the final pilot
> and TTH runs. For the current status, tests and numbers, use
> [../../RUN_GUIDE.md](../../RUN_GUIDE.md) and
> [../canonical-numbers.md](../canonical-numbers.md). This page is kept for the
> project history, not as the current source of truth.

**Date:** 2026-11-24
**Branch:** `feat/ml-desk-validation-m2`
**Pilot:** Chefchaouen
**Constraint:** **No field visits and no field interviews.** All validation must be desk-based: HCP distances, OSM/HOT data, satellite spot checks on screen, backtesting, and sensitivity analysis. We will not claim ground truth.

---

## 1. What is already done

| Area | Status | Evidence |
|---|---|---|
| Data acquisition | **Done** | 26/26 files, 488.5 MB, `data/raw/MANIFEST.csv` |
| Geoinfo bundle | **Verified** | 33/33 structural checks; `docs/data-verification.md` |
| Commune crosswalk | **Done** | 146 communes, 8 provinces, `data/interim/osm/tth_communes.gpkg` |
| Douar geolocation | **Done** | 3,017 douars with confidence tiers |
| Cost surface | **Done (pilot)** | Chefchaouen 30 m, 3 seasons |
| Access engine | **Done (pilot)** | 792 douars, 5 service tiers, 3 seasons, E2SFCA |
| R1 | **Done (pilot)** | Access table, RAI, Isolation Gap, isolation scores |
| M1 | **Done** | Pilot spatial CV MAE 13.9 min, R² 0.58; TTH pooled 13.8 / 0.57; see `../canonical-numbers.md` |
| Desk validation | **Done** | `../desk-validation.md`, 22.7 pp high-confidence gap (pilot) |
| M2 site suitability | **Done** | 511 feasible / 474 eligible pilot sites; spatial AUC 0.934 / AP 0.650; `../m2-siting.md` |
| R2 optimizer | **Done** | 27 plans (pilot); 216 health + 216 school TTH-wide; `../r2-scenarios.md` |
| School siting | **Done** | Official 151 schools; HCP 7–12 demand; 62.6% within 30 min; 13,383 beyond; school EARI group 35 douars / 1,653 children (pilot); `../school-siting.md` |
| API / PostGIS | **Health + school endpoints done** | schema v1.6.0; EARI/equity/constraint fields; `/school-scenarios`; `prediction_source`; reload required |
| Dashboard | **Done** | TTH-wide dashboard; see `../dashboard/README.md` |
| Tests | **Current:** 133 passed, 1 skipped | See `../RUN_GUIDE.md`; the skip is the expected missing-matrix 503 check because the matrix is present |
| Field validation | **Impossible** | replaced by desk validation |

**Known blockers / caveats**

- Road-graph build: **10,418 s (2.9 h)** for Chefchaouen. Needs optimization or a saved graph before M2.
- HCP distance correlation: **0.24** (paved road) and **0.327** (health). Interpret, do not overclaim.
- Ouezzane geolocation: **96% low-confidence** (489/509). Outside the pilot, visible for later.
- Facility inventory: bundle 1,522 vs local 1,521; type counts differ slightly. For M2, use the bundle's official inventory.
- Facility capacity: still type-based proxies.
- Land tenure, construction costs, flood/protected-area layers: not yet available.

---

## 2. Desk validation — what replaces field work

| Method | What it tests | Data | Limit |
|---|---|---|---|
| HCP distance correlation | Does the GIS time agree with an independent distance? | HCP douar distances | HCP distances are self-reported, not route times |
| Confidence-tier sensitivity | Are conclusions driven by low-confidence points? | `confidence` tiers | The low tier is a centroid fallback |
| Rank stability | Do the top 20 isolated douars survive excluding low confidence? | R1 table | Rank overlap is not ground truth |
| Threshold sensitivity | How do the numbers move with 45/60/75/90/120 min? | R1 table | Policy thresholds are assumptions |
| Equity analysis | Who is left behind? | population, vulnerability | No income data at douar level |
| Outlier review | Which douars disagree most with HCP distances? | residuals | A desktop review, not a visit |
| Satellite spot check | Do low-confidence points sit on built-up land? | OSM buildings / satellite basemap | Manual visual check only |
| Facility backtesting | Would the siting model rediscover existing facilities? | facility inventory + travel matrix | Plausibility, not optimality |
| Remote expert review | Do the results make sense to a local professional? | 3–5 video calls if available | Not a field survey |

**Rule:** every result we present must be labelled **desk-validated**, not field-validated.

---

## 3. Workstreams and sequence

### A. Data verification and canonical dataset — done

- Verified the geoinfo bundle: 146 communes, 3,017 douars, 792 access rows, identical headline metrics, same raster grid.
- Differences documented: facility type counts, OSM snapshot, row-level times.
- Decision: keep the local `data/interim` as the M1 working copy; use the bundle's facility inventory for M2.

### B. Desk validation + M1 hardening — 1–2 days

**B1. Desk validation — status 2026-11-24: done.** See `../desk-validation.md`.
- M1 error by confidence tier: MAE/RMSE/R²/Spearman.
- RAI and Isolation Gap by confidence tier.
- HCP distance correlation overall and by tier.
- Top-20 stability: all vs high-confidence only.
- Threshold sensitivity: 45/60/75/90/120 min.
- Equity: population-weighted mean, median, P90, Gini; bottom vulnerability quintile.
- Outlier table: top 20 positive and negative M1 residuals.
- Output: `docs/desk-validation.md`, `output/tables/desk_validation_*.csv`, `output/maps/desk_validation.png`.

**B2. M1 hardening**
- Proper split conformal intervals (calibration by commune, not only out-of-fold residuals).
- Ablation: terrain only, population only, road only, full, strict.
- Calibration by confidence tier.
- Update model card and `docs/m1-baseline.md`.
- Output: updated `models/m1_village_access/`, `output/tables/m1_ablation.csv`.

### C. M2 — site suitability and optimizer — 2–3 days

**C1. Travel-time matrix — done 2026-11-24.** 414,216 rows (523 × 792), no missing; validation gate 0.0024 min; see `../r2-scenarios.md`.
- Reuse the Stage 05 gateway graph. Save the graph once (`scipy.sparse.save_npz`) or save a gateway-to-gateway matrix.
- Candidate sites: 500 m grid inside Chefchaouen, slope < 15%, near a road, minimum catchment population (e.g., 1,500 within 30 min).
- Build `site × douar` times using the saved graph; cache the matrix.
- If the graph cannot be saved in time, fall back to a commune-level matrix and label it a prototype.

**C2. Site suitability — done 2026-11-24.** 523 candidate sites; spatial AUC 0.954 / AP 0.814; see `../m2-siting.md`.
- Positives: existing health centres (and collèges if time).
- Pseudo-absences: random points stratified by terrain and access.
- Features: slope, elevation, distance to road, building density, population in catchment, distance to existing same-type facility (self excluded), flood/protected proxies.
- Spatial CV; output suitability score + reasons.
- Caveat: existing placement is historical, not optimal; M2 is a feasibility prior.

**C3. Constrained optimizer — done 2026-11-24.** 27 scenarios; primary siting uses all 792 douars, high-confidence-only is a sensitivity (`--confidence high`); see `../r2-scenarios.md` and `../sensitivity.md`.
- MCLP first (maximise covered population within 60/90 min), then p-median.
- Constraints: budget, maximum travel time, bottom-quintile equity, existing facilities fixed.
- Three plans: efficient, balanced, equity-first.
- Output R2: selected sites, coverage, cost per person, equity, Pareto.
- Use editable costs from `config/parameters.yml`; mark as **[ASSUMPTION]**.

### D. R2 scenarios and sensitivity — done 2026-11-24

- Budgets: 4 / 8 / 12 M MAD.
- Thresholds: 60 / 90 / 120 min.
- Equity: bottom quintile constraint on/off.
- Compare plans; report rank stability.
- Output: `output/tables/r2_scenarios.csv`, `docs/r2-scenarios.md`.

### E. Integration handoff — done 2026-11-24

- Export R1/M1/R2 tables with a stable schema.
- API contract for Taha: `/douars`, `/communes`, `/scenarios`, `/r2`.
- Dashboard data for Rim: map layers, village card, M1 interval, confidence styling.
- One-page brief for the regional directorate.

### F. Report and pitch — draft done 2026-11-24

- Update the report with desk-validation language.
- One headline: **“Classic distance says 90.6% accessible; winter time says 60.7% — a 29.9 pp Isolation Gap.”**
- State the limitations before the jury asks.
- Prepare a 10-minute demo.

### G. School siting — done 2026-11-24

- Reuse the tier-agnostic site×douar matrix (no new matrix).
- 151 official MENPS primary schools; 473 new candidate sites (>1 km), 435 eligible after constraints.
- School presence model: spatial AUC 0.945 (pilot manifest).
- Baseline: 62.6% of the HCP 7–12 cohort within 30 min; 13,383 beyond.
- School EARI equity group: 35 douars / 1,653 children.
- 27 scenarios at 2/4/6 M MAD × 15/30/45 min × efficient/balanced/equity-first.
- See `../school-siting.md`.

---

## 4. Timeline

| Date | Work | Deliverable |
|---|---|---|
| **Nov 24** | Bundle verification, branch, plan | `docs/data-verification.md`, this plan |
| **Nov 25** | Desk validation + M1 hardening | `docs/desk-validation.md`, updated model card |
| **Nov 26** | Graph/matrix + candidate sites | `site × douar` matrix, `output/tables/candidate_sites.csv` |
| **Nov 27** | M2 suitability + MCLP/p-median | R2 plans, maps |
| **Nov 28** | R2 scenarios + sensitivity | `docs/r2-scenarios.md` |
| **Nov 29** | Integration handoff + report draft | schemas, one-pager |
| **Nov 30** | Deliverable freeze | R1 + R2 + report |
| **Dec 1–13** | Dashboard integration, polish, rehearsals | final demo |
| **Dec 14** | Final pitch | |

If the travel-time matrix is not ready by Nov 26, fall back to the commune-level MCLP and label it a prototype. Do not block the whole deliverable on the graph.

---

## 5. Branch and PR workflow

- Work only on `feat/ml-desk-validation-m2`.
- Small commits: one for verification/plan, one for desk validation, one for M2, one for R2.
- Open a PR to `main` after the first two commits; keep it draft until desk validation is green.
- One review from another member; no self-merge without a green `make test`.
- Never commit `data/raw/`, `data/interim/`, `.venv/`, model binaries or large rasters.
- Every new output table gets a short description in `docs/`.
- Update `pipelines/README.md` when a stage becomes real.

---

## 6. Definition of done

### Desk validation
- [x] M1 metrics by confidence tier.
- [x] HCP correlation table.
- [x] Threshold and rank-stability tables.
- [x] Equity metrics.
- [x] Outlier list.
- [x] `docs/desk-validation.md` with limitations.

### M2
- [x] Candidate sites with constraints.
- [x] Site suitability model with spatial CV and a model card.
- [x] MCLP/p-median with budget and equity.
- [x] Three plans and a Pareto table.
- [x] `docs/m2-siting.md`.

### R2
- [x] At least 3 budgets × 3 thresholds.
- [x] Coverage, cost per person, equity gap.
- [x] One map and one table.

### Integration
- [x] Stable CSV/Parquet schemas for Taha and Rim.
- [x] API contract documented.
- [x] One-page brief (`docs/one-page-brief.md`).

---

## 7. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| No field validation | High — claims are weaker | Desk validation, explicit “desk-validated” label, sensitivity, limitations |
| Low-confidence geolocation | High — wrong points | Confidence tiers; rank stability; hollow points on the map |
| 2.9 h graph build | High — blocks M2 | Save the graph/matrix once; optimize; fallback to commune-level |
| Facility classification differences | Medium — M2 supply differs | Use the bundle inventory; document the version |
| Capacity proxies | Medium — E2SFCA is approximate | Sensitivity; request Ministry data |
| No land tenure/flood/protected layers | Medium — site feasibility incomplete | Simple terrain/road filters; label as constraints not cadastre |
| Scope creep | High — nothing finishes | Freeze Nov 30; R3 optional; one facility type first |

---

## 8. What we will not do

- No field visits or interviews.
- No new heavy data downloads unless a task explicitly needs them.
- No R3 convoy in the core.
- No coordinate regression for M2.
- No claim that M1 is ground truth.
- No mixing the bundle and local facility inventories without a version label.

---

## 9. Immediate next actions

1. Commit the bundle verification and this plan.
2. Implement `pipelines/08_desk_validation.py`.
3. Harden M1 intervals and ablations.
4. Save the Stage 05 graph and build the `site × douar` matrix.
5. Start M2 candidate sites.
