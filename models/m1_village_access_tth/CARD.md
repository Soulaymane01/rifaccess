# M1 — Village access model (TTH (8 provinces))

**Purpose.** Estimate winter travel time to the nearest health centre where the
GIS access engine cannot run, and quantify the uncertainty. This is a
**surrogate** for the GIS, not a source of truth.

**Target.** `time_health_centre_winter_moderate_min` — computed by the access engine (Stage 05).

**Scope.** One pooled model across the 8 TTH provinces.
The pooled model is trained on 1939 located douars from 3017 total
douars; 1078 unlocated douars are excluded because their access target
is not defined. 1555 high-confidence,
384 medium.
38.2% of the HCP socio-economic and road-distance fields are missing (small douars).
**Coverage caveat.** Only 20 / 509 douars in Ouezzane have coordinates (3.9%); 489 douars remain unlocated and are excluded from training. The pooled model is not a substitute for field data in Ouezzane.


**Features.** Terrain, population/vulnerability, HCP road access, OSM road
distances, spatial context, and geolocation confidence. Direct service
distances (`dist_health_centre_km`, school/college distances) and all GIS
access-time columns are excluded. Coefficients are saved in `model.txt`; the
deployable pipeline is `model.joblib`.

**Model.** Ridge(alpha=1.0) on median-imputed, standardized features. Ridge won
the honest spatial CV on the Chefchaouen pilot and remains the production
surrogate. LightGBM, random forest and HistGradientBoosting are reported as
benchmarks in the model-selection notebook.

**Validation.** GroupKFold by commune, 5 folds over 119 commune
groups. Random KFold is reported only as a contrast to expose spatial leakage.

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 21.0 | 38.0 | 13.9 | -0.05 | -0.14 | -8.0 |
| Full, spatial CV | 14.0 | 24.6 | 9.9 | 0.56 | 0.71 | -0.1 |
| Strict, spatial CV | 19.1 | 33.7 | 13.8 | 0.17 | 0.48 | -0.1 |
| Full, random CV | 13.4 | 23.7 | 9.5 | 0.59 | 0.73 | 0.0 |

**Per-province out-of-fold metrics (same model).**

| Province | n | MAE (min) | R² | Spearman |
|---|---:|---:|---:|---:|
| Chefchaouen | 580 | 14.1 | 0.60 | 0.71 |
| Tanger-Assilah | 149 | 9.0 | -0.70 | 0.46 |
| M'diq-Fnideq | 16 | 13.9 | -1.17 | 0.16 |
| Fahs-Anjra | 114 | 8.4 | 0.13 | 0.49 |
| Al Hoceima | 429 | 18.2 | 0.60 | 0.75 |
| Larache | 329 | 11.0 | 0.25 | 0.62 |
| Tétouan | 302 | 15.7 | 0.51 | 0.80 |
| Ouezzane | 20 | 10.0 | -0.56 | 0.26 |

**80% interval.** The empirical 10–90% residual band covers
80% of out-of-fold observations (mean width
42.1 min). It is the interval used in R1.

**Limitations.** The target is the GIS estimate, not a field observation. The
model inherits the missing HCP fields and geolocation uncertainty. Unlocated
douars are not modelled; they are reported separately in the handoff.
Land cover is uniform in the cost surface. No field validation yet.

**Use.** Fill gaps and flag uncertainty; do not overwrite the GIS result. The
dashboard should show the interval, not only the point estimate.
