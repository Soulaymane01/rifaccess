# M1 — Village access model (Chefchaouen pilot)

**Purpose.** Estimate winter travel time to the nearest health centre where the
GIS access engine cannot run, and quantify the uncertainty. This is a
**surrogate** for the GIS, not a source of truth.

**Target.** `time_health_centre_winter_moderate_min` — computed by the access engine (Stage 05).

**Data.** 580 located Chefchaouen douars (out of 792);
212 unlocated douars are excluded from training because their access
target is not defined. 454 high-confidence,
126 medium.
20.7% of the HCP socio-economic and road-distance fields are missing (small douars).

**Features.** Terrain, population/vulnerability, HCP road access, OSM road
distances, spatial context, and geolocation confidence. Direct service
distances (`dist_health_centre_km`, school/college distances) and all GIS
access-time columns are excluded. Coefficients are saved in `model.txt`; the
deployable pipeline is `model.joblib`.

**Model.** Ridge(alpha=1.0) on median-imputed, standardized features. Ridge wins
the honest spatial CV on the located douars; LightGBM, random forest and
HistGradientBoosting are reported as benchmarks in the model-selection notebook.

**Validation.** GroupKFold by commune, 5 folds. Random KFold is reported only as
a contrast to expose spatial leakage.

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 21.0 | 30.0 | 15.9 | -0.05 | -0.15 | -5.8 |
| Full, spatial CV | 13.9 | 18.9 | 10.1 | 0.58 | 0.69 | 0.1 |
| Strict, spatial CV | 20.6 | 28.2 | 15.5 | 0.07 | 0.41 | -0.2 |
| Full, random CV | 12.6 | 17.3 | 9.5 | 0.65 | 0.75 | 0.3 |

**80% interval.** The empirical 10–90% residual band covers
80% of out-of-fold observations (mean width
45.5 min). It is the interval used in R1.

**Limitations.** The target is the GIS estimate, not a field observation. The
model inherits the missing HCP fields and geolocation uncertainty. Unlocated
douars are not modelled; they are reported separately in the handoff.
Land cover is uniform in the pilot cost surface. No field validation yet.

**Use.** Fill gaps and flag uncertainty; do not overwrite the GIS result. The
dashboard should show the interval, not only the point estimate.
