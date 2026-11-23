# M1 — Village access model (Chefchaouen pilot)

**Purpose.** Estimate winter travel time to the nearest health centre where the
GIS access engine cannot run, and quantify the uncertainty. This is a
**surrogate** for the GIS, not a source of truth.

**Target.** `time_health_centre_winter_moderate_min` — computed by the access engine (Stage 05).

**Data.** 792 Chefchaouen douars. 454 high-confidence,
126 medium, 212 low.
20.7% of the HCP socio-economic and road-distance fields are missing (small douars).

**Features.** Terrain, population/vulnerability, HCP road access, OSM road
distances, spatial context, and geolocation confidence. Direct service
distances (`dist_health_centre_km`, school/college distances) and all GIS
access-time columns are excluded.

**Validation.** GroupKFold by commune, 5 folds. Random KFold is reported only as
a contrast to expose spatial leakage.

| Model | MAE | RMSE | MedAE | R² | Spearman | Bias |
|---|---:|---:|---:|---:|---:|---:|
| Median baseline | 23.3 | 44.4 | 14.3 | -0.06 | -0.11 | -10.1 |
| Full, spatial CV | 15.4 | 31.8 | 9.7 | 0.46 | 0.77 | -3.0 |
| Strict, spatial CV | 20.9 | 40.0 | 12.5 | 0.14 | 0.48 | -5.6 |
| Full, random CV | 11.5 | 27.3 | 6.4 | 0.60 | 0.86 | -3.2 |

**80% interval.** Raw quantile models cover 43% (mean width
22.8 min). After calibration on out-of-fold residuals,
coverage is 80% (mean width
43.7 min). The calibrated interval is the one used in R1.

**Limitations.** The target is the GIS estimate, not a field observation. The
model inherits the 26.8% low-confidence geolocation and the missing HCP fields.
Land cover is uniform in the pilot cost surface. No field validation yet.

**Use.** Fill gaps and flag uncertainty; do not overwrite the GIS result. The
dashboard should show the interval, not only the point estimate.
