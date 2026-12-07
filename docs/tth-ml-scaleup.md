# TTH ML scale-up — Phase B + Phase C

**Status:** Phase B and Phase C complete for the seven new provinces; integrated
into the TTH-wide product. Chefchaouen remains the pilot validation baseline.

> **Official TTH numbers:** [canonical-numbers.md](canonical-numbers.md).
> **Run/demo the product:** [../RUN_GUIDE.md](../RUN_GUIDE.md).
> **Dashboard documentation:** [../dashboard/README.md](../dashboard/README.md).

## Scope

Provinces processed: `Tanger-Assilah`, `M'diq-Fnideq`, `Fahs-Anjra`,
`Al Hoceima`, `Larache`, `Tétouan`, `Ouezzane`.

All new outputs are province-scoped (`_<slug>`). Chefchaouen keeps its original
filenames and `output/handoff/` root. New handoffs are written to
`output/handoff/<slug>/`.

## Pipeline

```bash
# 06 — feature store, one file per province
python pipelines/06_features.py --province "Tanger-Assilah"
# ... the other six provinces

# 07 — one pooled M1 model, per-province R1 tables
python pipelines/07_m1.py --pooled

# 08 — desk validation against the pooled out-of-fold predictions
python pipelines/08_desk_validation.py --province "Tanger-Assilah"
# ... the other six provinces

# 09/10 — candidate sites and M2, with real 05b/05c constraints
python pipelines/09_sites.py --province "Tanger-Assilah"
python pipelines/10_m2_suitability.py --province "Tanger-Assilah"
# ... the other six provinces

# 11/12 — health R2 optimization and sensitivity
python pipelines/11_optimize.py --province "Tanger-Assilah"
python pipelines/12_sensitivity.py --province "Tanger-Assilah"
# ... the other six provinces

# 14/16 — official-school siting and validation
python pipelines/14_school_siting.py --province "Tanger-Assilah"
python pipelines/16_school_validation.py --province "Tanger-Assilah"
# ... the other six provinces

# 15/17/18 — EARI, capacity and engineering evidence
python pipelines/15_index_spike.py --province "Tanger-Assilah"
python pipelines/17_capacity_pressure.py --province "Tanger-Assilah"
python pipelines/18_engineering_evidence.py --province "Tanger-Assilah"
# ... the other six provinces

# 13 — province handoff package
python pipelines/13_handoff.py --province "Tanger-Assilah"
# ... the other six provinces

# Regional M1 diagnostic (separate from the canonical pooled predictions)
python scripts/14_m1_regional_predict.py
```

## M1 decision

M1 is **pooled across the 8 TTH provinces** (1,939 located douars out of 3,017).
Per-province M1 was evaluated first and rejected for the scale-up deliverable:
`M'diq-Fnideq` has only 16 located douars / 2 commune groups, and spatial CV was
unstable in several provinces.

Pooled out-of-fold results (`GroupKFold` by commune, 5 folds):

| Metric | Value |
|---|---:|
| MAE | 13.75 min |
| RMSE | 24.38 min |
| R² | 0.57 |
| Spearman | 0.73 |
| 80% calibrated coverage | 80.0% |

Per-province transfer is in `output/tables/m1_cv_metrics_by_province_tth.csv`
and `models/m1_village_access_tth/CARD.md`. Negative R² in small/urban provinces
(`M'diq-Fnideq`, `Tanger-Assilah`, `Ouezzane`) is a limitation of
commune-held-out validation at that sample size, not a hidden fallback.

`output/tables/m1_predictions_tth.csv` remains the canonical pooled product.
`scripts/14_m1_regional_predict.py` is a separate diagnostic with a smaller
regional feature set (MAE 20.15, R² 0.08); it writes
`output/tables/m1_predictions_regional_tth.csv` and
`models/m1_village_access_tth_regional/`.

## Candidate sites and M2

| Province | Candidate sites | M2 positives (located / total health centres) | Spatial AUC | Spatial AP |
|---|---:|---:|---:|---:|
| Tanger-Assilah | 644 | 36 / 42 | 0.999 | 0.989 |
| M'diq-Fnideq | 55 | 4 / 13 | 0.375 | 0.091 |
| Fahs-Anjra | 201 | 6 / 8 | 0.937 | 0.613 |
| Al Hoceima | 473 | 29 / 61 | 0.968 | 0.734 |
| Larache | 1,515 | 15 / 37 | 0.890 | 0.339 |
| Tétouan | 423 | 14 / 39 | 0.939 | 0.648 |
| Ouezzane | 84 | 22 / 43 | 0.998 | 0.995 |

`M'diq-Fnideq` has only four located health centres; its spatial CV is not a
reliable performance estimate. The scored sites remain a desk-screening prior.

## Phase C outputs

- `output/tables/r2_plans_<slug>.csv`, `r2_sites_<slug>.csv`
- `output/tables/r2_sensitivity_<slug>.csv`, `r2_sensitivity_summary_<slug>.csv`
- `output/tables/school_plans_<slug>.csv`, `school_sites_<slug>.csv`,
  `school_sites_scored_<slug>.csv`, `school_m2_cv_<slug>.csv`,
  `school_m2_importance_<slug>.csv`
- `output/tables/school_access_validation_<slug>.csv/json`
- `output/tables/index_spike_<slug>.csv`, `index_spike_summary_<slug>.json`,
  `index_equity_groups_<slug>.csv`, `index_r2_equity_comparison_<slug>.csv`,
  `index_top20_changes_<slug>.csv`, `index_spike_top_movers_<slug>.csv`
- `output/tables/health_capacity_pressure_<slug>.csv`,
  `r2_capacity_pressure_<slug>.csv`, `capacity_pressure_summary_<slug>.json`
- `output/tables/model_selection_*_<slug>.csv`,
  `decision_algorithms_8m_60_<slug>.csv`,
  `engineering_evidence_summary_<slug>.json`
- `output/maps/index_*_<slug>.png|svg`, `r2_plans_<slug>.png|svg`,
  `school_siting_<slug>.png|svg`,
  `engineering_*_<slug>.png`
- `models/school_site_suitability_<slug>/`
- `output/handoff/<slug>/` with `r1_villages.csv`, `r1_communes.csv`,
  `r2_plans.csv`, `r2_sites.csv`, and, where available, `school_plans.csv`,
  `school_sites.csv`, `manifest.json`

`r2_sites_<slug>.csv` has a header and zero rows for provinces whose 60-min
health coverage is already complete under the tested budgets (Tanger-Assilah,
M'diq-Fnideq, Fahs-Anjra, Ouezzane). The 27 plan rows are still exported.

## Data gaps and zero-fallback rules

- **Ouezzane:** 20 / 509 douars located (3.9%); 489 remain unlocated. The
  candidate grid, M2 and EARI use only the 20 located douars. Flagged in the
  model cards and handoff manifest.
- **M'diq-Fnideq:** only 4 / 13 health centres and 32 / 43 official schools are
  located. M2 spatial AUC is 0.375; the scored sites are a desk-screening prior.
- **Al Hoceima — HCP fix:** the HCP merge failed because Al Hoceima douar codes
  lost their leading zero. Geo normalized the codes and regenerated the access
  table. **462 / 559** douars now have HCP attributes (**355 / 429** located,
  **107 / 130** unlocated); **74 / 429** located douars remain genuinely
  missing and are not imputed. EARI, vulnerability, school siting and the HCP
  school-distance validation now run for Al Hoceima.
- **Unlocated facilities:** 220 TTH-wide, including 9 / 13 health centres in
  M'diq-Fnideq and 32 / 61 in Al Hoceima; they are excluded from M2 labels,
  never imputed, and recorded in each M2 `metrics.json`.
- **Constraints:** all seven candidate grids were re-run through 09/10 with the
  real 05b/05c tables. `eligible_for_r2` now excludes OSM protected areas and the
  JRC 100-year flood zone on the identical site grid.

## Interim archives

- `ml_phase_b_interim_for_geo.zip` — 14 candidate-site parquet files for Geo
  Step 3, no Chefchaouen and no Git-tracked outputs.
- `ml_phase_c_interim.zip` — 61 ML-generated per-province interim files
  (`features_*`, `r1_m1_*`, candidate sites/scored, M2 health/school training and
  school scored), no Geo 04/05/05b/05c files and no Chefchaouen.
- `ml_phase_c_al_hoceima_fix_interim.zip` — updated Al Hoceima features/school
  interims and the refreshed per-province `r1_m1_*` tables.

## Verification

```bash
python scripts/check_data.py --verify-sha256 --verify-interim --all-tth
pytest -q
```

The all-TTH audit covers the 3 shared layers + 6 datasets per province (51
datasets) and passes. The full test suite passes. No Geo-owned files
(`02`–`05c`, `integrity.py`, geo docs/tests) were modified.
