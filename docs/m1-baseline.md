# M1 baseline — village access model (Chefchaouen)

**Status:** baseline trained and validated on the Chefchaouen pilot.
**Target:** `time_health_centre_winter_moderate_min` — the GIS-computed winter travel time to the nearest health centre.
**Nature:** M1 is a **surrogate** for the access engine, not a source of truth. It learns to reproduce the GIS from terrain, population, road access and spatial context, so it can fill gaps and flag uncertainty.

---

## 1. Data

| Item | Value |
|---|---|
| Douars | **792** (Chefchaouen pilot) |
| High-confidence geolocation | **454** (57.3%) |
| Medium-confidence | **126** (15.9%) |
| Low-confidence | **212** (26.8%) |
| HCP socio-economic fields missing | **20.7%** (small douars, confidentiality) |
| Target median | **32.1 min** |
| Target P90 | **80.9 min** |

The HCP fields are missing for the smallest douars, which are also often the most remote. Missingness is kept as a feature (`hcp_missing`), not imputed silently.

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

**Excluded from the feature set:** all GIS access times, E2SFCA scores, isolation scores, RAI flags, leg 1/leg 2 times, and the HCP service distances (`dist_health_centre_km`, primary school, collège, lycée). Those are direct service proxies and would leak the target.

Two variants are trained:

- **Full**: includes the OSM road distances.
- **Strict**: excludes the OSM road distances, to test how much the model depends on the GIS road layer.

---

## 3. Validation

**Headline:** `GroupKFold` by commune, 5 folds. Entire communes are held out, so neighbouring douars cannot leak into the test set.

**Contrast only:** random `KFold`, 5 folds. It looks better because spatially autocorrelated neighbours are split across folds. It is not the headline metric.

| Model | MAE (min) | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 23.3 | 44.4 | 14.3 | −0.06 | −0.11 | −10.1 |
| **Full, spatial CV** | **15.4** | **31.8** | **9.7** | **0.46** | **0.77** | **−3.0** |
| Strict, spatial CV | 20.9 | 40.0 | 12.5 | 0.14 | 0.48 | −5.6 |
| Full, random CV | 11.5 | 27.3 | 6.4 | 0.60 | 0.86 | −3.2 |

**80% interval.** The raw quantile models cover only 43.1% of the spatial-CV observations. After calibration on out-of-fold residuals, coverage is **79.8%**, with a mean width of **43.7 min**. R1 uses the calibrated interval.

---

## 4. What drives the estimate

Top mean |SHAP| features (full model):

| Rank | Feature | Mean |SHAP| (min) |
|---|---|---:|
| 1 | `dist_osm_paved_km` | 9.96 |
| 2 | `dist_osm_carrossable_km` | 9.33 |
| 3 | `cost_winter_mod_spm` | 1.93 |
| 4 | `commune_area_km2` | 1.87 |
| 5 | `elevation_m` | 1.58 |
| 6 | `population_15km` | 1.32 |
| 7 | `dist_paved_road_km` | 1.23 |

The model is primarily a **road-access model**. The strict variant (without OSM road distance) drops from MAE 15.4 to 20.9 and from R² 0.46 to 0.14. That is the honest limit: if the road layer is missing, the model has much less signal.

---

## 5. Interpretation

- **Full model:** reproduces the GIS winter health time with a median absolute error of **9.7 min** and R² **0.46**. This is useful as a gap-filler and a sensitivity tool.
- **Strict model:** still better than the median baseline, but weak (R² 0.14). Terrain and population alone do not explain access.
- **Spatial vs random CV:** the gap (MAE 15.4 vs 11.5) is the spatial leakage we expected. Report the spatial CV.
- **Long tail:** the model under-predicts the most isolated douars (target > 200 min). Those are exactly the ones that matter most; do not use M1 alone to rank them. Keep the GIS value and the confidence tier.
- **Source of truth:** the target is the GIS estimate, not a field observation. This is a surrogate model; desk validation is still required, and field visits are not possible.
- **Confidence-aware:** the low tier has a negative correlation with HCP distances and drives the Isolation Gap (41.7 pp vs 22.7 pp for high-confidence). The top-20 ranking is unstable (7/20 overlap). See `desk-validation.md`.

---

## 6. Artifacts

| Artifact | Path |
|---|---|
| Model | `models/m1_village_access/model.txt` |
| Feature list | `models/m1_village_access/features.json` |
| Metrics | `models/m1_village_access/metrics.json` |
| Model card | `models/m1_village_access/CARD.md` |
| Out-of-fold R1 table | `data/interim/r1_m1_chefchaouen.parquet` |
| Predictions | `output/tables/m1_predictions.csv` |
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

1. **Desk validation**: HCP distances, confidence tiers, outlier review and sensitivity. Field visits are not possible; see `desk-validation.md`.
2. **Improve the interval**: proper conformal prediction with a held-out calibration set, not only out-of-fold residuals.
3. **Add land cover**: the pilot cost surface uses a uniform land-cover factor; ESA WorldCover can improve the terrain signal.
4. **Scale**: run the geo pipeline on all TTH after the road-graph performance fix (currently 2.9 h for Chefchaouen).
5. **M2**: site suitability + constrained optimizer, using this R1 table and the fused facility inventory.
6. **Dashboard**: show the M1 interval, not only the point estimate; use hollow points for low-confidence douars.

**One-line message for the jury:** *The ML does not replace the GIS; it learns where the GIS is likely to be uncertain and fills the gaps with an explicit interval.*
