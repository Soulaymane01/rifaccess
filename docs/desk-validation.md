# Desk validation — R1 and M1 (Chefchaouen)

**Date:** 2026-11-24
**Branch:** `feat/ml-desk-validation-m2`
**Data:** local `data/interim` (the set used for the M1 baseline)
**Constraint:** no field visits or interviews. This is **desk validation**, not ground truth.

**Verdict:** R1 is usable, but it must be **confidence-aware**. The headline Isolation Gap of **29.9 pp** (all douars) is inflated by the low-confidence geolocation tier. The high-confidence-only gap is **22.7 pp**, which is still a strong finding. The top-20 priority list is not stable enough to publish without a confidence filter.

---

## 1. M1 by confidence tier

| Tier | n | MAE (min) | RMSE | MedAE | R² | Spearman | Bias | 80% coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All | 792 | 15.4 | 31.8 | 9.7 | 0.46 | 0.77 | −3.0 | 79.8% |
| High | 454 | **13.2** | 19.3 | 9.4 | **0.54** | 0.73 | −1.9 | 81.9% |
| Medium | 126 | 13.3 | 17.6 | 9.7 | 0.49 | 0.76 | +2.2 | 79.4% |
| Low | 212 | **21.5** | 52.9 | 10.1 | 0.39 | 0.83 | −8.4 | 75.5% |

The low tier is roughly **1.6× worse** than the high tier in MAE. It is diagnostic, not decision-grade.

---

## 2. RAI and Isolation Gap by confidence

| Tier | Population | Classic RAI | Time RAI summer | Time RAI winter | Gap summer | Gap winter |
|---|---:|---:|---:|---:|---:|---:|
| All | 349,519 | 90.6% | 72.7% | 60.7% | 17.8 pp | **29.9 pp** |
| High | 213,618 | 91.3% | 77.8% | 68.6% | 13.5 pp | **22.7 pp** |
| Medium | 50,213 | 93.9% | 76.3% | 53.5% | 17.7 pp | 40.5 pp |
| Low | 85,688 | 86.9% | 58.1% | 45.2% | 28.7 pp | **41.7 pp** |

The low-confidence population is **24.5%** of the pilot but contributes a disproportionate share of the winter gap. The medium tier also has a large winter gap (40.5 pp).

**What to say:** *“High-confidence douars: classic RAI 91.3%, winter time-based RAI 68.6% — a 22.7 pp gap. Including low-confidence geolocation, the gap rises to 29.9 pp.”*

---

## 3. Correlation with HCP distances

The HCP douar table has an independent distance column (self-reported, not a route time). Use it as a sanity check, not as truth.

| Pair | Tier | n | Spearman | Pearson |
|---|---|---:|---:|---:|
| Winter health time vs HCP health distance | All | 628 | 0.312 | 0.105 |
| | High | 372 | **0.481** | 0.339 |
| | Medium | 94 | 0.376 | 0.312 |
| | Low | 162 | **−0.064** | −0.103 |
| Winter road time vs HCP paved-road distance | All | 628 | 0.252 | 0.296 |
| | High | 372 | **0.344** | 0.415 |
| | Medium | 94 | 0.460 | 0.237 |
| | Low | 162 | **−0.093** | 0.141 |

The **low-confidence tier has no meaningful correlation** with the HCP distances. The centroid fallback is not geographically reliable. High and medium tiers are the only ones with a defensible signal.

---

## 4. Rank stability

Top-20 and top-50 overlap between the full ranking and the high-confidence-only ranking:

| Ranking | Top-20 overlap | Top-50 overlap |
|---|---:|---:|
| Isolation score, winter | **7 / 20** | 20 / 50 |
| M1 predicted winter health time | **3 / 20** | 14 / 50 |

The priority list is **unstable**. Low- and medium-confidence douars dominate the top of the full ranking. A public “top 20 most isolated douars” list would be misleading without a confidence filter.

**Product rule:** show the ranking with confidence, and provide a “high-confidence only” toggle. Do not publish a top-20 list from the all-douar model.

---

## 5. Health-centre threshold sensitivity

| Threshold | Population beyond | % of pilot | Flagged population |
|---:|---:|---:|---:|
| 45 min | 84,896 | 24.3% | 84,896 |
| 60 min | 52,980 | 15.2% | 52,980 |
| 75 min | 34,106 | 9.8% | 34,106 |
| 90 min | 18,600 | 5.3% | 18,600 |
| 120 min | 5,832 | 1.7% | 6,298 |

The 60-minute threshold is a policy choice, not a natural fact. The cost curve is steep between 45 and 75 minutes.

---

## 6. Equity by vulnerability quintile

Quintiles are equal-sized by rank; population is not equal because vulnerability is correlated with douar size.

| Quintile | n | Population | Mean winter health time | P90 | Coverage ≤60 min | Isolated |
|---|---:|---:|---:|---:|---:|---:|
| Q1 lowest | 159 | 84,232 | 34.5 | 76.4 | 87.9% | 12.1% |
| Q2 | 158 | 78,720 | 36.5 | 75.5 | 86.7% | 13.3% |
| Q3 | 158 | 21,246 | **49.4** | **114.7** | **66.1%** | **33.9%** |
| Q4 | 158 | 100,188 | 36.9 | 77.4 | 85.8% | 14.2% |
| Q5 highest | 159 | 65,133 | 36.4 | 76.9 | 83.2% | 16.8% |

**Interpretation:** the middle quintile (Q3) has the worst access in this pilot. This is counter-intuitive and likely reflects the geography of small, dispersed douars rather than a clean poverty gradient. `vulnerability_pct` is a dependency ratio, not a poverty measure. Report it as a **signal**, not a conclusion.

---

## 7. Outlier review (desktop)

Examples from `output/tables/desk_outliers.csv`:

| Douar | Commune | Confidence | True GIS time | M1 prediction | Residual | Why it matters |
|---|---|---|---:|---:|---:|---|
| 1510709205001 | Talambote | high | 0.2 min | 79.0 | +78.8 | A facility is effectively at the douar; M1 over-predicts from road distance |
| 1510909205008 | Bni Rzine | low | 65.6 | 123.6 | +58.0 | Low-confidence location; M1 has no reliable signal |
| 1510513202008 | Laghdir | medium | 48.7 | 103.0 | +54.3 | M1 over-predicts; check the nearest-facility assignment |
| 1510919202003 | Ouaouzgane | high | 88.8 | 130.6 | +41.7 | High true isolation; M1 under-estimates the tail |

The model **under-predicts the most isolated douars** (target > 200 min). Keep the GIS value for those; do not use M1 alone to rank them.

---

## 8. What this changes

1. **Headline:** report high-confidence and all-douar versions. Use high-confidence for the primary claim.
2. **Dashboard:** show confidence; provide a high-confidence filter; style low-confidence points as hollow/muted.
3. **M1:** decision-grade for high/medium; low tier is diagnostic. Report by tier.
4. **M2:** use high-confidence demand points for primary siting; treat low-confidence as a sensitivity.
5. **Geolocation:** improving the low tier (building clusters, satellite) is now the highest-value data task. Ouezzane is 96% low-confidence and is not usable yet.
6. **Validation language:** say **desk-validated**, not field-validated.

---

## 9. Limitations

- No field data. HCP distances are self-reported and not route times.
- HCP socio-economic fields are missing for 20.7% of douars.
- Low-confidence geolocation has a negative correlation with HCP distances.
- Facility capacity is a type-based proxy.
- R2 now excludes protected areas and the JRC 100-year flood; legal land/forest
  tenure is still not modelled. This section evaluates Stage 05/M1, not R2 siting.
- The target is the GIS estimate; M1 is a surrogate, not ground truth.

---

## 10. Artifacts

| Artifact | Path |
|---|---|
| M1 by confidence | `output/tables/desk_m1_by_confidence.csv` |
| RAI by confidence | `output/tables/desk_rai_by_confidence.csv` |
| HCP correlation | `output/tables/desk_hcp_correlation.csv` |
| Rank stability | `output/tables/desk_rank_stability.csv` |
| Threshold sensitivity | `output/tables/desk_threshold_sensitivity.csv` |
| Equity | `output/tables/desk_equity.csv` |
| Outliers | `output/tables/desk_outliers.csv` |
| Summary JSON | `output/tables/desk_validation_summary.json` |
| Plot | `output/maps/desk_validation.png` |
| Script | `pipelines/08_desk_validation.py` |

Reproduce:

```bash
.venv/bin/python pipelines/08_desk_validation.py
```
