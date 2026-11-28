# Data verification — geoinfo handoff bundle

**Bundle:** `$RIFACCESS_BUNDLE` (defaults to the local `data/` directory)
**Verified:** 2026-11-24; rechecked 2026-11-26 after the JRC flood layers were added.
**Script:** `scripts/verify_data_bundle.py`
**Result:** **33/33 structural checks pass.**

---

## 1. What the bundle contains

A self-contained copy of the geo pipeline output:

```
data/
├── raw/
│   ├── hcp/douars_tta_rgph2024.xlsx
│   ├── hcp/rgph2024_commune_indicators.xlsx
│   ├── osm/morocco-latest.osm.pbf
│   ├── dem/ (8 Copernicus tiles)
│   └── MANIFEST.csv
└── interim/
    ├── osm/tth_communes.gpkg / .geojson
    ├── douars_geolocated.parquet / .geojson
    ├── douars_access_chefchaouen.parquet / .csv
    ├── douars_chefchaouen_terrain.csv
    ├── facilities_tth.parquet / .geojson
    ├── hcp_douars.csv
    ├── tth_communes.csv
    └── rasters/ (DEM, slope, cost, access)
```

It does not contain the ML feature store or M1 outputs (those were created after the handoff).

---

## 2. Core checks

| Check | Expected | Bundle | Local repo | Status |
|---|---|---|---:|---|
| Communes | 146 | **146** | 146 | PASS |
| Unique commune codes | 146 | **146** | 146 | PASS |
| Douars | 3,017 | **3,017** | 3,017 | PASS |
| Chefchaouen access rows | 792 | **792** | 792 | PASS |
| Access columns | 64 | **64** | 64 | PASS |
| HCP `commune_code` / `commune_fr` | present | **present** | present | PASS |
| HCP code mapping mismatches | 0 | **0** | 0 | PASS |
| Raster CRS | EPSG:32630 | **EPSG:32630** | EPSG:32630 | PASS |
| Raster resolution | 30 m | **30 m** | 30 m | PASS |
| Raster shape | 2802 × 3607 | **2802 × 3607** | 2802 × 3607 | PASS |
| Manifest keys (incl. supplements) | 32 | **32** | 32 | PASS |

---

## 3. Headline metrics — identical

| Metric | Bundle | Local repo |
|---|---:|---:|
| Classic RAI (≤ 2 km) | **91.8%** | 91.8% |
| Time-based RAI, summer | **77.5%** | 77.5% |
| Time-based RAI, winter moderate | **65.7%** | 65.7% |
| Isolation Gap, summer | **14.3 pp** | 14.3 pp |
| Isolation Gap, winter | **26.1 pp** | 26.1 pp |
| Population > 60 min from health centre, summer | **8,525** | 8,525 |
| Population > 60 min from health centre, winter | **38,534** | 38,534 |

The headline numbers are the same, so the handoff is safe to use for R1.

---

## 4. Differences to know about

These are **re-run differences**, not structural failures.

### 4.1 Facility inventory

| Type | Bundle | Local repo |
|---|---:|---:|
| Primary school | 649 | 649 |
| Collège | 438 | 438 |
| Health centre | 307 | 307 |
| Hospital | 108 | 108 |
| **Total** | **1,502** | **1,502** |

The 2026-11-28 zero-fallback revision reconciled the local copy with the
bundle: the facility inventory is now identical, and the access table has the
same 792 rows (580 located / 212 unlocated). The old 1,521/1,522 discrepancy is
resolved.

### 4.2 Row-level access times

| Column | Mean absolute difference | Max absolute difference |
|---|---:|---:|
| `time_health_centre_summer_min` | **0.24 min** | 25.18 min |
| `time_health_centre_winter_moderate_min` | **0.30 min** | 28.82 min |
| `isolation_score_winter_moderate` | **0.42 points** | 14.30 points |
| `e2sfca_health_winter_moderate` | **0.16** | 8.89 |

The distributions and headline metrics match. After the 2026-11-28 copy, the
local and bundle access tables are byte-identical for the columns used here.
The old row-level differences were caused by the synthetic fallback and are no
longer present.

### 4.3 OSM snapshot and manifest

The bundle's OSM PBF is **244,732,474 bytes**; the local copy is **244,645,215 bytes**. The bundle's `MANIFEST.csv` is a copy of the earlier manifest and still records the old size/hash, so the manifest does **not** reflect the actual OSM file in the bundle.

**Action:** if the bundle's raw OSM is used to re-run stages, regenerate the manifest and record the new hash. For now, the interim outputs are consistent with the bundle's own run.

---

## 5. Conclusion

- The bundle is the **expected geoinfo handoff**.
- It contains the coherent set: 146 communes, 3,017 douars, 792 Chefchaouen
  access rows (580 located), 1,502 facilities, the seasonal cost surfaces and
  the access rasters.
- The local `data/interim` is now the 2026-11-28 copy of the bundle and is the
  working copy for **M1/M2**.
- Do not mix inventories from older runs; the current facility count is 1,502
  and the current matrix is 511 × 580 = 296,380.
- The 469 MB bundle stays outside git. It is a local shared reference, not a repo artifact.

Reproduce:

```bash
.venv/bin/python scripts/verify_data_bundle.py
```

Evidence: `output/tables/data_bundle_verification.csv`.
