# Engineering evidence — why these models and algorithms

**Purpose.** This page records the model-selection and algorithm-selection
evidence behind RifAccess. It is not a second model; it is the audit trail for
the choices already made in the pipeline.

**Reproduce**

```bash
.venv/bin/python pipelines/18_engineering_evidence.py
```

Executed notebooks:

- `notebooks/00_data_engineering.ipynb`
- `notebooks/01_m1_model_selection.ipynb`
- `notebooks/02_m2_model_selection.ipynb`
- `notebooks/03_decision_algorithms.ipynb`

Fold-level variability is included as `*_fold_mean` / `*_fold_std` columns in the CSVs; the tables below show the out-of-fold headline.

Machine-readable outputs:

- `output/tables/model_selection_m1.csv`
- `output/tables/model_selection_m2_health.csv`
- `output/tables/model_selection_m2_school.csv`
- `output/tables/decision_algorithms_8m_60.csv`
- `output/tables/engineering_evidence_summary.json`

---

## 1. Validation protocol

### M1 — regression

- Target: `time_health_centre_winter_moderate_min` (GIS estimate).
- **GroupKFold by commune, 5 folds.** All douars of a commune are held out
  together, so the model never sees a neighbouring village from the same
  commune.
- A random KFold is not used as the headline; it leaks spatial neighbours and
  inflates the score. The production model card reports it only as a contrast.

### M2 — presence classification

- Positive: existing health centres / official primary schools.
- Negative: candidate sites more than 2 km from any existing facility
  (pseudo-absences).
- **StratifiedGroupKFold by commune, 5 folds.**
- Metrics: **AUC**, **average precision (AP)**, Brier. AP is the primary metric
  because positives are the minority.

### R2 — decision algorithms

- Same 792 douars, 456 eligible health sites, same travel-time matrix.
- Same budget, threshold and per-site cost.
- Metrics: coverage gain, people reached, equity-group people newly covered,
  mean time after, cost.

---

## 2. M1 — why LightGBM?

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| **LightGBM** | **15.41** | 31.78 | **9.67** | 0.460 | **0.768** | −2.97 |
| Random forest | 15.55 | 31.36 | 9.58 | 0.474 | 0.761 | −1.22 |
| HistGradientBoosting | 15.56 | **30.43** | 10.03 | **0.504** | 0.741 | −0.89 |
| Ridge | 16.71 | 51.47 | 10.70 | −0.418 | 0.758 | −1.95 |
| Median baseline | 23.32 | 44.42 | 14.28 | −0.056 | −0.105 | −10.09 |

**Decision: LightGBM.**

- It has the **lowest MAE** and the **best Spearman rank correlation**—the two
  metrics closest to R1 prioritisation.
- HistGradientBoosting has better RMSE/R². That is a real trade-off and is not
  hidden; R1 ranks villages, so MAE/rank are the decision-relevant metrics.
- LightGBM gives native **quantile objectives** for the 10–90% interval and
  **TreeSHAP** for explanation, both used in the product.
- It handles the 20.7% missing HCP fields without a separate imputer.
- Training is seconds for 792 douars.

**Not claimed:** LightGBM is not universally best. If the objective were pure
RMSE, HistGradientBoosting would be defensible.

### Feature ablation — are the OSM road distances worth it?

Removing the OSM road/path distances and keeping only the HCP self-reported road
distances degrades the best M1 MAE from **15.41** to **20.85 min**, and the best
rank correlation from **0.768** to roughly **0.50**. The full feature set is not
decoration; it carries a large part of the spatial signal. The notebook shows
the full comparison.

---

## 3. M2 — why LightGBM for health, and the school caveat

### Health centres

| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| **LightGBM** | **0.954** | **0.814** | 0.081 |
| HistGradientBoosting | 0.941 | 0.781 | 0.080 |
| Random forest | 0.934 | 0.726 | 0.069 |
| Logistic regression | 0.863 | 0.634 | 0.130 |
| Prevalence baseline | 0.399 | 0.144 | 0.142 |

**Decision: LightGBM.** Best AUC and AP; the non-linear terrain/road context is
real (logistic regression loses ~0.09 AUC and ~0.18 AP).

### Primary schools

| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| Random forest | **0.959** | **0.941** | **0.066** |
| **LightGBM** | 0.951 | 0.934 | 0.082 |
| HistGradientBoosting | 0.950 | 0.931 | 0.084 |
| Logistic regression | 0.889 | 0.856 | 0.124 |
| Prevalence baseline | 0.455 | 0.299 | 0.219 |

**Decision: keep LightGBM, document the caveat.**

- Random forest is marginally better (≤ 0.008 AUC, ≤ 0.007 AP, better Brier).
- LightGBM is retained for one model family, native NaN handling, quantile /
  TreeSHAP tooling and consistency with the health model.
- If the school model were optimised in isolation, **Random forest is a
  defensible alternative**. This is the honest engineering conclusion.

---

## 4. R2 — why MCLP, not p-median or a suitability ranking?

At **8M MAD / 60 min / 4M MAD per site**, 2 sites:

| Algorithm | Sites | Coverage gain | People reached | Equity newly covered | Mean time after |
|---|---:|---:|---:|---:|---:|
| **MCLP efficient** | 2 | **+2.41 pp** | **8,440** | 0 | 36.03 |
| **MCLP balanced** | 2 | +1.77 pp | 6,192 | 985 | 36.25 |
| **MCLP equity-first** | 2 | +0.69 pp | 2,397 | **1,519** | 36.62 |
| MCLP efficient — no commune cap | 2 | +2.41 pp | 8,440 | 0 | 36.03 |
| Exact p-median (k = 2) | 2 | 0.00 pp | 0 | 0 | 36.75 |
| Greedy max coverage | 2 | +2.41 pp | 8,440 | 0 | 36.03 |
| Greedy p-median | 2 | +0.05 pp | 165 | 165 | 36.77 |
| M2 suitability top-k | 2 | 0.00 pp | 0 | 0 | 36.83 |

**Decision: MCLP.**

- MCLP directly maximises covered demand under the threshold, budget and
  one-site-per-commune constraints.
- **Greedy max coverage matches MCLP here** at k = 2. That is a useful baseline,
  but greedy has no optimality guarantee and cannot encode the equity floor.
- **Exact p-median** minimises mean time, not the 60-min coverage threshold; it
  reaches **0** people under the threshold. Greedy p-median reaches only 165.
  Both solve a different policy objective.
- **M2 top-k** reaches zero. A suitability score is a presence prior, not a
  siting decision.
- CP-SAT returns `OPTIMAL` / `FEASIBLE`, and the production runs use one worker
  and seed 42 for repeatability. The exact solver also scales to larger budgets
  and the equity-first/balanced variants, which greedy does not.

The notebook also shows 4M and 12M budgets; the same ordering holds.

---

## 5. What this evidence does not prove

- It does not validate the GIS travel times against field observations.
- It does not prove the pseudo-absences are true absences; M2 remains a
  presence prior.
- It does not prove the selected coordinates are optimal in reality; they are
  options under the stated scenario.
- It does not replace the capacity/land data gaps; those are data questions.

It does prove that the **model family and decision algorithm were chosen with
measured evidence and explicit trade-offs**, not by preference.
