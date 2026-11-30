# TTH ML scale-up — Phase B

**Status:** Phase B complete for the seven new provinces. Phase C is intentionally
not run: `05b`/`05c` inputs do not exist for the new candidate grids yet.

**Branch:** `feat/tth-ml-scaleup`

## Scope

Chefchaouen remains the intact pilot baseline. All new outputs are province-scoped
(`_<slug>`) and the pilot filenames are preserved.

Provinces processed: `Tanger-Assilah`, `M'diq-Fnideq`, `Fahs-Anjra`,
`Al Hoceima`, `Larache`, `Tétouan`, `Ouezzane`.

## Pipeline

```bash
# 06 — feature store, one file per province
python pipelines/06_features.py --province "Tanger-Assilah"
python pipelines/06_features.py --province "M'diq-Fnideq"
# ... the other five provinces

# 07 — one pooled M1 model, per-province R1 tables
python pipelines/07_m1.py --pooled

# 08 — desk validation against the pooled out-of-fold predictions
python pipelines/08_desk_validation.py --province "Tanger-Assilah"
# ... the other six provinces

# 09 — candidate sites (no 05b/05c constraints yet)
python pipelines/09_sites.py --province "Tanger-Assilah"
# ... the other six provinces

# 10 — M2 feasibility prior per province
python pipelines/10_m2_suitability.py --province "Tanger-Assilah"
# ... the other six provinces
```

## M1 decision

M1 is **pooled across the 8 TTH provinces** (1,939 located douars out of 3,017).
Per-province M1 was evaluated first and rejected for the scale-up deliverable:
`M'diq-Fnideq` has only 16 located douars / 2 commune groups, and spatial CV was
unstable in several provinces.

Pooled out-of-fold results (`GroupKFold` by commune, 5 folds):

| Metric | Value |
|---|---:|
| MAE | 13.97 min |
| RMSE | 24.59 min |
| R² | 0.56 |
| Spearman | 0.71 |
| 80% calibrated coverage | 80.0% |

The per-province transfer is reported in
`output/tables/m1_cv_metrics_by_province_tth.csv` and in
`models/m1_village_access_tth/CARD.md`. Negative R² in small/urban provinces
(`M'diq-Fnideq`, `Tanger-Assilah`, `Ouezzane`) is a limitation of commune-held-out
validation at that sample size, not a hidden fallback.

Pooled predictions are exported as `data/interim/r1_m1_<slug>.parquet` for the
seven new provinces. `data/interim/r1_m1_chefchaouen.parquet` and the pilot M1
artifacts were not overwritten.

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

## Data gaps and zero-fallback rules

- **Ouezzane:** 20 / 509 douars located (3.9%); 489 remain unlocated. The
  candidate grid and M2 pseudo-absences use only the 20 located douars. Flagged
  in the M1 and M2 cards.
- **Al Hoceima:** `vulnerability_pct` is entirely missing in the interim data.
  Desk-validation equity quintiles and `mean_isolation_score` are reported as
  unavailable. M1 uses fold-internal median imputation for this feature (the
  imputer is fitted inside each GroupKFold training fold); no douar coordinate
  or access-time target is imputed.
- **Unlocated facilities:** 220 TTH-wide, including 9 / 13 health centres in
  `M'diq-Fnideq` and 32 / 61 in `Al Hoceima`. They are excluded from M2 labels,
  never imputed, and the counts are recorded in each M2 `metrics.json`.
- **Constraints:** no `05b`/`05c` files exist for the new grids, so candidate
  sites carry `constraint_status = constraints_not_available` and
  `eligible_for_r2 = 1`. Geo must run Step 3 before Phase C.

## Outputs

- `data/interim/features_<slug>.parquet` (git-ignored)
- `data/interim/r1_m1_<slug>.parquet` (git-ignored)
- `data/interim/candidate_sites_<slug>.parquet` (git-ignored)
- `data/interim/candidate_sites_<slug>_scored.parquet` (git-ignored)
- `ml_phase_b_interim_for_geo.zip` — 14 candidate-site parquet files, no
  Chefchaouen and no Git-tracked outputs
- `output/tables/m1_cv_metrics_tth.csv`
- `output/tables/m1_cv_metrics_by_province_tth.csv`
- `output/tables/desk_*_<slug>.csv/json`
- `output/tables/m2_suitability_sites_<slug>.csv`
- `models/m1_village_access_tth/`
- `models/m2_site_suitability_<slug>/`
- `output/maps/m1_validation_tth.png`
- `output/maps/m2_candidate_sites_<slug>.png|svg`
- `output/maps/m2_suitability_<slug>.png|svg`
- `output/maps/desk_validation_<slug>.png`

## Verification

```bash
python scripts/check_data.py --verify-sha256 --verify-interim
pytest -q
```

Raw SHA-256 integrity and the Chefchaouen interim audit pass. The full test
suite passes (126 passed, 1 skipped). No Geo-owned files (`02`–`05c`,
`integrity.py`, geo docs/tests) were modified.
