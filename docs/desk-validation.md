# Desk validation — R1 and M1 (Chefchaouen)

**Date:** 2026-11-28
**Data:** zero-fallback `data/interim` revision (580 located / 212 unlocated pilot douars)
**Constraint:** no field visits or interviews. This is **desk validation**, not ground truth.

**Verdict:** R1 is usable. The all-located Isolation Gap is **26.1 pp**, and the
high-confidence-only gap is **22.7 pp**. The medium tier has a larger winter gap
(40.5 pp) and is less certain. The 212 unlocated douars cannot be validated at
all; they are counted with blank access fields, not assigned synthetic times.
With them excluded, the top-20 ranking is much more stable than in the old
792-douar version.

---

## 1. M1 by confidence tier

| Tier | n | MAE (min) | RMSE | MedAE | R² | Spearman | Bias | 80% coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All located | 580 | 13.9 | 18.9 | 10.1 | 0.58 | 0.687 | +0.1 | 80.0% |
| High | 454 | **13.6** | 18.4 | 10.8 | **0.62** | 0.672 | −0.4 | 81.9% |
| Medium | 126 | 14.8 | 21.0 | 8.6 | 0.39 | 0.724 | +2.0 | 73.0% |
| Unlocated | 212 | — | — | — | — | — | — | — |

The medium tier is slightly worse in MAE and has a lower interval coverage. It
remains usable with its interval, but it is less certain than the high tier.
The 212 unlocated douars have no target and no prediction; they are not in the
error table.

---

## 2. RAI and Isolation Gap by confidence

| Tier | Population | Classic RAI | Time RAI summer | Time RAI winter | Gap summer | Gap winter |
|---|---:|---:|---:|---:|---:|---:|
| All (located denominator) | 349,519 total / 263,831 located | 91.8% | 77.5% | 65.7% | 14.3 pp | **26.1 pp** |
| High | 213,618 | 91.3% | 77.8% | 68.6% | 13.5 pp | **22.7 pp** |
| Medium | 50,213 | 93.9% | 76.3% | 53.5% | 17.7 pp | 40.5 pp |
| Unlocated | 85,688 | — | — | — | — | — |

The unlocated population is **24.5%** of the pilot. Its access flags are blank,
so it is excluded from the RAI rates rather than counted as “not isolated”. The
medium tier has a large winter gap (40.5 pp) and deserves its own caveat.

**What to say:** *“High-confidence douars: classic RAI 91.3%, winter time-based
RAI 68.6% — a 22.7 pp gap. Across all located douars the gap is 26.1 pp. The
212 unlocated douars are reported separately and cannot be scored.”*

---

## 3. Correlation with HCP distances

The HCP douar table has an independent distance column (self-reported, not a route time). Use it as a sanity check, not as truth.

| Pair | Tier | n | Spearman | Pearson |
|---|---|---:|---:|---:|
| Winter health time vs HCP health distance | All located | 466 | 0.421 | 0.322 |
| | High | 372 | **0.432** | 0.334 |
| | Medium | 94 | 0.430 | 0.286 |
| Winter road time vs HCP paved-road distance | All located | 466 | 0.374 | 0.393 |
| | High | 372 | **0.344** | 0.415 |
| | Medium | 94 | 0.460 | 0.237 |

All three correlations are now positive and moderate. The old low tier had a
negative correlation because those points were synthetic centroids; removing the
fake coordinates removes that artefact. The remaining 466 rows are the located
douars that also have an HCP distance; the 114 located douars with a suppressed
HCP distance are excluded pairwise.

---

## 4. Rank stability

Top-20 and top-50 overlap between the full ranking and the high-confidence-only ranking:

| Ranking | Top-20 overlap | Top-50 overlap |
|---|---:|---:|
| Isolation score, winter | **18 / 20** | 38 / 50 |
| M1 predicted winter health time | **17 / 20** | 39 / 50 |

Once the 212 unlocated douars are removed, the priority list is much more
stable. It is not perfectly stable: medium-confidence douars still move, so the
product should show the confidence tier and offer a high-confidence-only view.
The old “7/20” instability was driven by synthetic points, not by genuine
ambiguity among located villages.

**Product rule:** show the ranking with confidence, and provide a
“high-confidence only” toggle. Do not mix unlocated douars into the ranked list.

---

## 5. Health-centre threshold sensitivity

| Threshold | Population beyond | % of located | Flagged population |
|---:|---:|---:|---:|
| 45 min | 69,527 | 26.4% | 69,527 |
| 60 min | 38,534 | 14.6% | 38,534 |
| 75 min | 18,376 | 7.0% | 18,376 |
| 90 min | 7,087 | 2.7% | 7,087 |
| 120 min | 2,388 | 0.9% | 2,854 |

The 60-minute threshold is a policy choice, not a natural fact. The cost curve is steep between 45 and 75 minutes.

---

## 6. Equity by vulnerability quintile

Quintiles are equal-sized by rank; population is not equal because vulnerability is correlated with douar size.

| Quintile | n | Population | Mean winter health time | P90 | Coverage ≤60 min | Isolated |
|---|---:|---:|---:|---:|---:|---:|
| Q1 lowest | 94 | 52,152 | 33.6 | 69.6 | 88.3% | 11.7% |
| Q2 | 93 | 50,384 | 33.8 | 75.4 | 89.1% | 10.9% |
| Q3 | 93 | 58,033 | 37.0 | 71.2 | 85.4% | 14.6% |
| Q4 | 93 | 56,911 | 37.9 | 72.9 | 85.8% | 14.2% |
| Q5 highest | 93 | 36,098 | **39.7** | **88.2** | **79.5%** | **20.5%** |

**Interpretation:** the gradient is now monotonic in the expected direction:
the most vulnerable quintile has the longest mean and P90 travel time and the
lowest 60-min coverage. `vulnerability_pct` is a dependency ratio, not a poverty
measure, so report it as a **signal**, not a conclusion.

---

## 7. Outlier review (desktop)

Examples from `output/tables/desk_outliers.csv`:

| Douar | Commune | Confidence | True GIS time | M1 prediction | Residual | Why it matters |
|---|---|---|---:|---:|---:|---|
| 1510513202011 | Laghdir | high | 48.7 min | 108.2 | +59.5 | A facility is effectively at the douar; M1 over-predicts from road distance |
| 1510909206001 | Bni Rzine | high | 0.2 | 56.1 | +56.0 | The douar is next to a facility; the model sees remoteness instead |
| 1510513202008 | Laghdir | medium | 48.7 | 101.2 | +52.5 | M1 over-predicts; check the nearest-facility assignment |
| 1510919204006 | Ouaouzgane | medium | 17.5 | 61.9 | +44.4 | Medium-confidence location; M1 has a weak signal |

The largest residuals are **over-predictions** where a facility is very close to
the douar or the HCP geometry is coarse. The extreme isolated tail remains
uncertain in both directions. Keep the GIS value where it exists and show the
interval; do not use M1 alone to rank the tail.

---

## 8. What this changes

1. **Headline:** report high-confidence and all-located versions. Use
   high-confidence for the primary claim; use all-located for coverage.
2. **Dashboard:** show confidence; provide a high-confidence filter; style
   **unlocated** douars as hollow/muted with “no coordinates”.
3. **M1:** decision-grade for high and medium; the medium interval is wider.
4. **M2:** use located demand points for siting; unlocated douars cannot be
   routed and are a separate data gap, not a sensitivity.
5. **Geolocation:** localising the remaining 212 pilot douars (and 1,078
   region-wide) is the highest-value data task.
6. **Validation language:** say **desk-validated**, not field-validated.

---

## 9. Limitations

- No field data. HCP distances are self-reported and not route times.
- HCP socio-economic fields are missing for 20.7% of douars.
- 212 pilot douars (85,688 people) and 1,078 region-wide douars have no
  coordinates; they cannot be routed or validated.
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
