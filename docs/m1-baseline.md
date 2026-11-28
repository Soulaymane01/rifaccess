# M1 baseline — village access model (Chefchaouen)

**Status:** retrained on the 2026-11 zero-fallback data revision.
**Target:** `time_health_centre_winter_moderate_min` — the GIS-computed winter travel time to the nearest health centre.
**Nature:** M1 is a **surrogate** for the access engine, not a source of truth. It learns to reproduce the GIS from terrain, population, road access and spatial context, so it can fill gaps and flag uncertainty.

---

## 1. Data

| Item | Value |
|---|---|
| Douars in the pilot inventory | **792** |
| Located douars with a GIS target | **580** (454 high, 126 medium) |
| Unlocated douars | **212** (85,688 people) |
| HCP socio-economic fields missing | **20.7%** (small douars, confidentiality) |
| Target median | **35.1 min** |
| Target P90 | **78.3 min** |

Only the **580 located douars** are used for training and cross-validation.
The 212 unlocated douars have `lat = NaN`, `lon = NaN`, no geometry and no
target; they are kept in the handoff with blank M1 fields. They are never
imputed from a commune centroid or a random point.

The HCP fields are missing for the smallest douars, which are also often the
most remote. Missingness is kept as a feature (`hcp_missing`).

---

## 2. Features and leakage guard

| Group | Features |
|---|---|
| Terrain | elevation, slope, summer/winter cost per metre, walking speed |
| Population | population, households, share <15, share 60+, population 15+, vulnerability percentile, missing flag |
| Road access (HCP) | distance to paved road, distance to carrossable road |
| Road access (OSM) | distance to OSM paved/carrossable road — **full model only** |
| Spatial context | population within 5/10/15 km, distance to commune centroid, commune population, area, douar count |
| Confidence | confidence score, confidence tier, geolocation method |

Spatial context is computed only for located douars. Unlocated rows keep `NaN`
context; they are not assigned a synthetic point.

**Excluded from the feature set:** all GIS access times, E2SFCA scores,
isolation scores, RAI flags, leg 1/leg 2 times, and the HCP service distances
(`dist_health_centre_km`, primary school, collège, lycée). Those are direct
service proxies and would leak the target.

Two variants are trained:

- **Full**: includes the OSM road distances.
- **Strict**: excludes the OSM road distances, to test how much the model
  depends on the GIS road layer.

---

## 3. Model choice and validation

**Headline:** `GroupKFold` by commune, 5 folds. Entire communes are held out, so
neighbouring douars cannot leak into the test set.

**Contrast only:** random `KFold`, 5 folds. It looks better because spatially
autocorrelated neighbours are split across folds. It is not the headline metric.

The production model is a **Ridge(alpha=1.0)** pipeline: median imputation,
standardisation, then linear regression. Ridge wins the honest 580-douar
comparison on both decision-relevant metrics. LightGBM, random forest and
HistGradientBoosting are retained as benchmarks in
`notebooks/01_m1_model_selection.ipynb` and `docs/engineering-evidence.md`.

| Model | MAE (min) | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 21.03 | 29.96 | 15.95 | −0.05 | −0.15 | −5.78 |
| **Ridge, full, spatial CV** | **13.88** | **18.95** | **10.09** | **0.58** | **0.687** | **0.08** |
| Ridge, strict, spatial CV | 20.63 | 28.17 | 15.53 | 0.073 | 0.407 | −0.20 |
| Ridge, full, random CV | 12.61 | 17.35 | 9.51 | 0.648 | 0.751 | 0.30 |

**80% interval.** The empirical 10–90% band of out-of-fold residuals covers
**80.0%** of observations, with a mean width of **45.5 min**. R1 uses this
conformal-style interval. No separate quantile model is required.

The comparison table is in `output/tables/model_selection_m1.csv`; the
production metrics are in `models/m1_village_access/metrics.json`.

---

## 4. What drives the estimate

Top absolute standardised coefficients (full Ridge model). Coefficients are in
minutes per standard deviation of the feature; positive means longer estimated
travel time.

| Rank | Feature | |Coefficient| |
|---|---|---:|
| 1 | `cost_summer_spm` | 23.38 |
| 2 | `cost_winter_sev_spm` | 17.53 |
| 3 | `dist_osm_paved_km` | 15.16 |
| 4 | `dist_osm_carrossable_km` | 11.59 |
| 5 | `population_10km` | 8.96 |
| 6 | `confidence_score` | 7.46 |
| 7 | `population_15km` | 5.41 |
| 8 | `slope_pct` | 4.94 |
| 9 | `slope_rise_run` | 4.88 |
| 10 | `pop_15_plus` | 4.85 |

The model is primarily a **road-access and terrain-cost model**. The strict
variant (without OSM road distance) drops from MAE 13.88 to 20.63 and from
R² 0.58 to 0.073. That is the honest limit: if the road layer is missing, the
model has much less signal.

---

## 5. Interpretation

- **Full model:** reproduces the GIS winter health time with a median absolute
  error of **10.1 min** and R² **0.58**. This is useful as a gap-filler and a
  sensitivity tool.
- **Strict model:** still better than the median baseline, but weak (R² 0.073).
  Terrain and population alone do not explain access.
- **Spatial vs random CV:** the gap (MAE 13.88 vs 12.61) is the spatial leakage
  we expected. Report the spatial CV.
- **By confidence:** high-confidence MAE **13.62**, medium **14.84**. The
  medium tier is slightly harder, not catastrophically so, but it remains less
  certain and should be shown with its interval.
- **Long tail:** the model still under-predicts some isolated douars. Keep the
  GIS value where it exists and show the interval; do not use M1 alone to rank
  the extreme tail.
- **Source of truth:** the target is the GIS estimate, not a field observation.
  This is a surrogate model; desk validation is still required, and field visits
  are not possible.
- **Unlocated douars:** excluded from M1 and from the targets. They are counted
  in `r1_villages.csv` with `geolocation_confidence = "unlocated"` and blank
  access, EARI and ABI fields.

---

## 6. Artifacts

| Artifact | Path |
|---|---|
| Deployable model | `models/m1_village_access/model.joblib` |
| Coefficient table | `models/m1_village_access/model.txt` |
| Feature list | `models/m1_village_access/features.json` |
| Metrics | `models/m1_village_access/metrics.json` |
| Model card | `models/m1_village_access/CARD.md` |
| Out-of-fold R1 table | `data/interim/r1_m1_chefchaouen.parquet` (792 rows, 212 blank) |
| Predictions | `output/tables/m1_predictions.csv` (792 rows, 212 blank) |
| Metrics table | `output/tables/m1_cv_metrics.csv` |
| Feature importance | `output/tables/m1_feature_importance.csv` |
| Validation plot | `output/maps/m1_validation.png` |
| Feature store | `data/interim/features_chefchaouen.parquet` |

Reproduce:

```bash
.venv/bin/python pipelines/06_features.py
.venv/bin/python pipelines/07_m1.py
```

---

## 7. Next steps

1. **Desk validation:** HCP distances, confidence tiers, outlier review and
   sensitivity. Field visits are not possible; see `desk-validation.md`.
2. **Improve the interval:** proper split-conformal calibration with a held-out
   calibration set, not only out-of-fold residuals.
3. **Add land cover:** the pilot cost surface uses a uniform land-cover factor;
   ESA WorldCover can improve the terrain signal.
4. **Scale:** run the geo pipeline on all TTH after the road-graph performance
   fix (currently 2.9 h for Chefchaouen).
5. **M2:** site suitability + constrained optimizer, using this R1 table and the
   fused facility inventory.
6. **Dashboard:** show the M1 interval; style **unlocated** douars as hollow or
   muted points with a clear “no coordinates” label.

**One-line message for the jury:** *The ML does not replace the GIS; it learns
where the GIS is likely to be uncertain and fills the gaps with an explicit
interval. Unlocated villages are counted, not invented.*
