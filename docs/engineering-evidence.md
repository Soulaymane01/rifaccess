# Engineering evidence — why these models and algorithms

> **Scope:** Chefchaouen pilot evidence. TTH-wide product numbers are in [canonical-numbers.md](canonical-numbers.md).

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

Fold-level variability is included as `*_fold_mean` / `*_fold_std` columns in
the CSVs; the tables below show the out-of-fold headline.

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
- **580 located douars only.** The 212 unlocated douars have no target and are
  excluded, not imputed.
- **GroupKFold by commune, 5 folds.** All douars of a commune are held out
  together, so the model never sees a neighbouring village from the same
  commune.
- A random KFold is not used as the headline; it leaks spatial neighbours and
  inflates the score. The production model card reports it only as a contrast.

### M2 — presence classification

- Positive: 33 existing health centres / 142 located official primary schools.
- Negative: 320 candidate sites more than 2 km from any existing facility
  (pseudo-absences).
- **StratifiedGroupKFold by commune, 5 folds.**
- Metrics: **AUC**, **average precision (AP)**, Brier. AP is the primary metric
  because positives are the minority.

### R2 — decision algorithms

- Same **580 located douars**, **457 new eligible health sites**, same
  **296,380-row** travel-time matrix.
- Same budget, threshold and per-site cost.
- Metrics: coverage gain, people reached, equity-group people newly covered,
  mean time after, cost.

---

## 2. M1 — why Ridge?

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| **Ridge** | **13.88** | **18.95** | **10.09** | **0.580** | **0.687** | 0.08 |
| Random forest | 15.11 | 20.50 | 11.80 | 0.509 | 0.666 | 0.09 |
| LightGBM | 15.53 | 21.64 | 11.95 | 0.453 | 0.677 | −0.87 |
| HistGradientBoosting | 15.72 | 21.21 | 11.73 | 0.474 | 0.646 | 0.79 |
| Median baseline | 21.03 | 29.96 | 15.95 | −0.049 | −0.154 | −5.78 |

**Decision: Ridge(alpha=1.0) with median imputation and standardisation.**

- It has the **lowest MAE** and the **best Spearman rank correlation** — the
  two metrics closest to R1 prioritisation.
- It also has the **best R²** and RMSE on this sample. There is no metric on
  which a tree model clearly wins.
- The fold-to-fold MAE standard deviation is 2.91 min for Ridge, versus 1.79
  for random forest and 1.87 for LightGBM. Ridge's headline advantage is not
  concentrated in one commune split; the notebook shows the fold table.
- The model is transparent: standardised coefficients are directly inspectable.
- The 80% interval is built from out-of-fold residual quantiles and reaches
  nominal coverage (80.0%, mean width 45.5 min). A separate quantile model is
  not required.

**Not claimed:** Ridge is not universally best. LightGBM remains a defensible
choice when native missing-value handling, a very large feature set or
TreeSHAP is required. On this dataset, the measured evidence points to Ridge.

### Feature ablation — are the OSM road distances worth it?

For the winning Ridge model, removing the OSM road/path distances and keeping
only the HCP self-reported road distances degrades MAE from **13.88** to
**20.63 min**, R² from **0.58** to **0.073**, and rank correlation from
**0.687** to **0.407**. The full feature set is not decoration; it carries a
large part of the spatial signal. The notebook shows the full comparison.

---

## 3. M2 — LightGBM for health, the school caveat

### Health centres

| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| **LightGBM** | 0.934 | **0.650** | **0.064** |
| Logistic regression | **0.939** | 0.630 | 0.087 |
| Random forest | 0.889 | 0.645 | 0.064 |
| HistGradientBoosting | 0.887 | 0.498 | 0.076 |
| Prevalence baseline | 0.337 | 0.076 | 0.087 |

**Decision: LightGBM.** Best average precision and calibration on the positive
class. Logistic regression has a marginally higher AUC but loses AP and is much
less well calibrated. For a presence prior, AP is the primary metric.

### Primary schools

| Model | AUC | AP | Brier |
|---|---:|---:|---:|
| Random forest | **0.957** | **0.942** | **0.066** |
| **LightGBM** | 0.945 | 0.929 | 0.079 |
| HistGradientBoosting | 0.943 | 0.926 | 0.081 |
| Logistic regression | 0.900 | 0.863 | 0.116 |
| Prevalence baseline | 0.483 | 0.299 | 0.213 |

**Decision: keep LightGBM, document the caveat.**

- Random forest is better (0.012 AUC, 0.013 AP, Brier 0.066 vs 0.079).
- LightGBM is retained for one model family, native NaN handling, quantile /
  TreeSHAP tooling and consistency with the health model.
- If the school model were optimised in isolation, **Random forest is a
  defensible alternative**. This is the honest engineering conclusion.

---

## 4. R2 — why MCLP, not p-median or a suitability ranking?

At **8M MAD / 60 min / 4M MAD per site**, 2 sites:

| Algorithm | Sites | Coverage gain | People reached | Equity newly covered | Mean time after |
|---|---:|---:|---:|---:|---:|
| **MCLP efficient** | 2 | **+3.49 pp** | **9,198** | 928 | 35.17 |
| **MCLP balanced** | 2 | +3.49 pp | 9,198 | 928 | 35.17 |
| **MCLP equity-first** | 2 | +1.88 pp | 4,969 | **1,462** | 36.03 |
| MCLP efficient — no commune cap | 2 | +4.00 pp | 10,560 | 0 | 35.02 |
| Exact p-median (k = 2) | 2 | 0.00 pp | 0 | 0 | 36.43 |
| Greedy max coverage | 2 | +3.49 pp | 9,198 | 928 | 35.38 |
| Greedy p-median | 2 | +0.06 pp | 165 | 165 | 36.59 |
| M2 suitability top-k | 2 | 0.00 pp | 0 | 0 | 36.79 |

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

The notebook also shows 4M and 12M budgets; the same ordering holds. The
production handoff (`r2_plans.csv`) and this table now use the same equity mask
and agree exactly on the 8M/60 plans.

---

## 5. What this evidence does not prove

- It does not validate the GIS travel times against field observations.
- It does not prove the pseudo-absences are true absences; M2 remains a
  presence prior.
- It does not prove the selected coordinates are optimal in reality; they are
  options under the stated scenario.
- It does not replace the capacity/land data gaps; those are data questions.
- It does not model the 212 unlocated pilot douars; they are outside the
  routing and are reported separately.

It does prove that the **model family and decision algorithm were chosen with
measured evidence and explicit trade-offs**, not by preference.
