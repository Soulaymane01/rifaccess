# Data — inventory, direct links and first findings

**Status:** 19 source groups downloaded as 26 files, **488.5 MB**, recorded in `data/raw/MANIFEST.csv`.
**Scope:** Tanger-Tétouan-Al Hoceima (TTH/TTA), 146 communes.
**Rule:** raw data is immutable and git-ignored. Only the manifest and this document are committed.

---

## 1. The short version

We have enough to start the access engine:

- **3,017 rural douars** from HCP, with population, age, housing and **average distance to paved road, carrossable road, primary school, collège, lycée and health centre/hospital**.
- **146 commune polygons** extracted from OSM `admin_level=8`, split across the 8 provinces.
- **OSM Morocco PBF** (233 MB) for roads, tracks, facilities and boundaries.
- **8 Copernicus DEM tiles** (30 m) covering TTH.
- **WorldPop 2024** (100 m) for population disaggregation.
- **Facility point layers:** 883 health and 1,625 education points in TTH from HOT/OSM; 888 health points from Healthsites.
- **Official facility lists:** 24 hospitals, 299 primary health establishments and ~1,300 schools in TTH (region-string filter), with no coordinates in the source. Stage 05c geocodes the **151 Chefchaouen primary schools**; TTH-wide geocoding remains.

The two data facts that change the plan:

1. **The HCP douar file has distances, not coordinates.** The distances are a ready-made validation layer for the access engine. The missing coordinates are still the main data risk.
2. **The OSM/HOT facility points are urban-biased.** They cluster in Tanger, Tétouan and Al Hoceima and are sparse in rural communes. We cannot use them alone as the facility inventory; we must fuse them with the official lists and geocode.

---

## 2. What was downloaded

| Group | Files | Size | Local path |
|---|---|---:|---|
| HCP census | 4 | 12.4 MB | `data/raw/hcp/` |
| Official health lists | 3 | 250 KB | `data/raw/facilities/health/` |
| Official education lists | 3 | 985 KB | `data/raw/facilities/education/` |
| Healthsites + HOT points | 4 | 12.3 MB | `data/raw/facilities/` |
| Administrative boundaries | 2 | 2.3 MB | `data/raw/boundaries/` |
| OSM Morocco | 1 | 233.3 MB | `data/raw/osm/` |
| WorldPop | 1 | 19.7 MB | `data/raw/worldpop/` |
| Copernicus DEM | 8 | 207.4 MB | `data/raw/dem/` |
| **Total** | **26** | **488.5 MB** | `data/raw/` |

The exact URL, size, SHA-256, licence and download status of every file are in **`data/raw/MANIFEST.csv`**. The machine-readable source list is **`config/sources.json`**.

---

## 3. The five data facts

### 3.1 The douar file covers the whole region

| Fact | Value |
|---|---|
| Douars | **3,017** |
| Provinces | **8** (Chefchaouen 792, Al Hoceima 559, Ouezzane 509, Larache 439, Tétouan 406, Tanger-Assilah 149, Fahs-Anjra 145, M'diq-Fnideq 18) |
| Rural communes | **129** |
| Fractions | **591** |
| Rural population in the file | **1,382,463** |
| HCP regional rural population | 1,391,407 (difference 0.6%, likely suppressed small douars) |

The douar code has 12–13 digits and is not a fixed-width key. Keep it as a string in the pipeline.

### 3.2 The file has six distance columns — and no coordinates

The household sheet contains the average distance from the douar's homes to the nearest:

| Column | Indicator | Mean (km) | Median (km) | P90 (km) | Max (km) | Missing |
|---|---|---:|---:|---:|---:|---:|
| 18 | Paved road | 2.82 | 1.20 | 7.44 | 44.47 | 19.5% |
| 19 | Carrossable road | 0.91 | 0.56 | 1.77 | 23.09 | 19.5% |
| 20 | Primary school | 1.76 | 1.42 | 3.30 | 27.47 | 19.5% |
| 21 | Collège | 9.47 | 7.75 | 18.94 | 50.00 | 19.5% |
| 22 | Lycée | 13.33 | 10.03 | 26.38 | 79.99 | 19.5% |
| 23 | Health centre / hospital | 9.68 | 7.75 | 19.28 | 70.28 | 19.5% |

**Why it matters:** this is an independent, douar-level distance layer. It can validate the access engine, calibrate its bias, and serve as a fallback feature where OSM is incomplete.

**The bias to state:** 19.5% of douars have no distance because they have fewer than 30 households or a low declaration rate. These are often the smallest and most remote douars, which is exactly where the model must be careful.

### 3.3 The official facility lists have no coordinates

| Source | Rows (national) | TTH-ish rows | Coordinates? |
|---|---:|---:|---|
| Hospitals 2025 (MSPS) | 184 | 24 | **No** |
| Primary health establishments 2025 (MSPS) | 3,248 | 299 | **No** |
| Primary schools 2026 (MENPS) | 7,963 | 890 | **No** |
| Collèges 2026 (MENPS) | 2,401 | 250 | **No** |
| Qualifiant 2026 (MENPS) | 1,653 | 184 | **No** |

They do have names, commune, province and category. That is enough to **join** them to a point layer, but not enough to map them directly.

### 3.4 The point layers are urban-biased

| Layer | TTH points | What it gives us | Limitation |
|---|---:|---|---|
| HOT/OSM health | **883** | point geometry, names, amenity/healthcare tags | dense in cities, sparse in rural communes |
| HOT/OSM education | **1,625** | point geometry, names, amenity tags | same |
| Healthsites | **888** | point geometry, 35 tags | beds/doctors/nurses fields are empty in TTH |

See `output/maps/tth_facilities.png`. The visual is the argument for **entity resolution**: official list + OSM point + geocoding + confidence.

### 3.5 Boundaries and terrain are ready

- **146 communes** extracted from OSM `admin_level=8` and clipped to the 8 TTH provinces. Saved in `data/interim/osm/tth_communes.gpkg`.
- **8 DEM tiles**, 30 m, EPSG:4326, 3,600 × 3,600 pixels each. Example: `N35_00_W006_00` covers 35–36°N, 6–5°W, sampled max 2,119 m.
- **WorldPop 2024**, 100 m, Morocco.
- **OSM PBF**, 233 MB; layers: points, lines, multilinestrings, multipolygons, other_relations.

---

## 4. Direct links

### Census and population

| Dataset | Direct link | Local file |
|---|---|---|
| HCP RGPH 2024 — commune indicators | https://www.hcp.ma/file/242671/ | `data/raw/hcp/rgph2024_commune_indicators.xlsx` |
| HCP CEE 2023/2024 — economic establishments | https://www.hcp.ma/file/242672/ | `data/raw/hcp/cee2023_2024_commune.xlsx` |
| HCP CEE 2023/2024 — final supplement | HCP email | `data/raw/data_supp/cartographie_des_etablissements_economiques__cee_2023_2024_,_principaux_resultats_par_commune,_rgph_2024,_tta (2) (1).xlsx` |
| HCP RGPH 2024 — demographic/socio-economic supplement | HCP email | `data/raw/hcp/demographic_socioeconomic_indicators_tta_rgph2024.xlsx` |
| HCP RGPH 2024 — urban housing supplement | HCP email | `data/raw/hcp/housing_indicators_tta_2024.xlsx` |
| HCP — official XY for Tanger-Assilah douars | HCP email | `data/raw/data_supp/XY_Douars_Tanger Assilah (2) (1).xlsx` |
| HCP — douars, population and households (TTH) | https://www.hcp.ma/region-tanger/attachment/2814273/ | `data/raw/hcp/douars_tta_rgph2024.xlsx` |
| HCP — regional note RGPH 2024 (PDF) | https://m.hcp.ma/file/244113 | `data/raw/hcp/note_regionale_rgph2024_tta.pdf` |
| RGPH 2024 platform (Superset API) | https://resultats2024.rgphapps.ma | — |
| WorldPop 2024, 100 m | https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2024/MAR/v1/100m/constrained/mar_pop_2024_CN_100m_R2025A_v1.tif | `data/raw/worldpop/...tif` |

### Health and education

| Dataset | Page | Local file |
|---|---|---|
| MSPS — hospital list 2025 | https://data.gov.ma/data/fr/dataset/la-liste-des-hopitaux | `data/raw/facilities/health/hospitals_2025.xlsx` |
| MSPS — primary health establishments 2025 | https://data.gov.ma/data/fr/dataset/repartition-des-etablissements-de-soins-de-sante-primaire-par-categorie-2020 | `data/raw/facilities/health/essp_2025.xlsx` |
| MSPS — primary health establishments 2024 | https://data.gov.ma/data/fr/dataset/la-liste-des-hopitaux | `data/raw/facilities/health/primary_health_establishments_2024.xlsx` |
| MENPS — public primary schools, July 2026 | https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-primaire | `data/raw/facilities/education/primary_schools_2026.xlsx` |
| MENPS — public collèges, July 2026 | https://data.gov.ma/data/fr/dataset/liste-de-etablissements-publics-collegial | `data/raw/facilities/education/colleges_2026.xlsx` |
| MENPS — public qualifiant, July 2026 | https://data.gov.ma/data/fr/dataset/liste-des-etablissements-publics-qualifiants | `data/raw/facilities/education/qualifiant_2026.xlsx` |
| Healthsites Morocco | https://data.humdata.org/dataset/morocco-healthsites | `data/raw/facilities/health/healthsites_ma.csv` |
| HOT/OSM health facilities | https://data.humdata.org/dataset/hotosm_mar_health_facilities | `data/raw/facilities/health/hotosm_mar_health_facilities.parquet` |
| HOT/OSM education facilities | https://data.humdata.org/dataset/hotosm_mar_education_facilities | `data/raw/facilities/education/hotosm_mar_education_facilities.parquet` |

The exact XLSX resource URL for each data.gov.ma file is in `data/raw/MANIFEST.csv`.

### Boundaries, roads, terrain

| Dataset | Direct link | Local file |
|---|---|---|
| OSM Morocco (Geofabrik) | https://download.geofabrik.de/africa/morocco-latest.osm.pbf | `data/raw/osm/morocco-latest.osm.pbf` |
| HDX COD-AB Morocco | https://data.humdata.org/dataset/cod-ab-mar | `data/raw/boundaries/mar_admin_boundaries.geojson.zip` |
| GADM 4.1 level 4 | https://geodata.ucdavis.edu/gadm/gadm4.1/json/gadm41_MAR_4.json.zip | `data/raw/boundaries/gadm41_MAR_4.json.zip` |
| Copernicus DEM GLO-30 | https://copernicus-dem-30m.s3.amazonaws.com | `data/raw/dem/` |

DEM tile pattern:

```
https://copernicus-dem-30m.s3.amazonaws.com/
  Copernicus_DSM_COG_10_N35_00_W006_00_DEM/
  Copernicus_DSM_COG_10_N35_00_W006_00_DEM.tif
```

---

## 5. What is deferred (and why)

These are documented in `config/sources.json` but not downloaded: they are heavy, need an account, or are not needed for Week 1.

| Dataset | Link | Why deferred |
|---|---|---|
| ESA WorldCover 10 m | https://esa-worldcover.org | 3°×3° tiles, ~1–3 GB each; needed for the land-cover friction |
| Overture buildings | https://docs.overturemaps.org/guides/buildings/ | Global GeoParquet; needed for douar geolocation |
| Microsoft buildings | https://planetarycomputer.microsoft.com/dataset/ms-buildings | Fallback building footprints |
| WSF 2019 | https://geoservice.dlr.de/web/datasets/wsf | 10 m settlement mask; useful for geolocation |
| CHIRPS | https://www.chc.ucsb.edu/data/chirps | Rainfall for winter scenarios |
| ERA5-Land | https://cds.climate.copernicus.eu | Temperature and snow; API download |
| MODIS MOD10A2 | https://nsidc.org/data/mod10a2 | Snow cover; 500 m, 8-day |
| WDPA | https://www.protectedplanet.net | Protected areas for site constraints |
| JRC Global Flood Hazard | https://data.jrc.ec.europa.eu | Flood risk for candidate sites |
| Ookla Open Data | https://ookla-open-data.s3.amazonaws.com | **CC BY-NC-SA**: non-commercial; optional connectivity layer |
| OpenCellID | https://opencellid.org | Free token required |
| Giga | https://maps.giga.global | School cross-check; Morocco coverage to verify |
| Kontur Population | https://geodata-eu-central-1-kontur-public.s3.amazonaws.com/kontur_datasets/kontur_population_MA_20220630.gpkg.gz | Alternative 400 m population grid |
| GHSL | https://human-settlement.emergency.copernicus.eu/download.php | Settlement and population cross-check |

**Do not download these until the access engine needs them.** The first cost surface can run with a uniform land-cover factor and the DEM; WorldCover can be added later.

---

## 6. What we still need to request

These are not open files; they need a phone call or an email.

| Need | Who | Why it matters |
|---|---|---|
| **Facility capacity** — staff, beds, consultations, classrooms | Ministry of Health / AREF | E2SFCA is a proxy without it; capacity changes the access score |
| **School transport and boarding** (Dar Taliba) | AREF / MENPS | A collège 10 km away may be reachable by transport, not walking |
| **Planned investments 2027–2030** | Regional directorate / communes | Backtesting and realistic R2 scenarios |
| **Winter road closures** | Local contacts, communes, drivers | The winter factors are assumptions without it |
| **Land tenure and construction costs** | Communes / ANEP | A site feasible on terrain may not be available |
| **Remote validation contacts (optional)** | Teachers, health workers, associations | Video/phone review; field visits are not possible, so desk validation covers the gap |

---

## 7. Data rules

1. **CRS.** Store in EPSG:4326; compute distances in EPSG:32630 (metres). Never measure in degrees.
2. **Commune crosswalk.** OSM `admin_level=8` has names but no HCP code. 140/146 names match automatically; 6 need manual review (`Sebt Azzinate`, `Ain Lahsan`, `Souk L'qolla`, `Sahel`, `Rissana Chamalia`, `Rissana Janoubia`).
3. **Douar codes.** Keep as strings. The code length varies (12–13 digits) and is not a reliable numeric key.
4. **Missing distances.** 19.5% of douars have no distance. Flag them; do not impute silently.
5. **Facility coordinates.** Official lists have no coordinates. Use OSM/HOT/healthsites, geocode, and attach a confidence. Do not route to a commune centroid as if it were a facility.
6. **Raw data is immutable.** Never edit `data/raw/`. Write cleaned outputs to `data/interim/` or `data/processed/`.
7. **Manifest.** Every download is recorded with URL, size, SHA-256, licence and status.
8. **Licences.** OSM is ODbL; data.gov.ma is ODbL; GADM is non-commercial; Ookla is CC BY-NC-SA. Check before any commercial use.

---

## 8. How to download and check

```bash
# list every source, including the deferred ones
python3 scripts/download_data.py --list

# download the core set (skips existing files)
make data
# or
python3 scripts/download_data.py --tier core

# verify 26/26 files
make data-check

# download a single source
python3 scripts/download_data.py --only hcp_douars,osm_maroc_pbf

# force a re-download
python3 scripts/download_data.py --only hcp_douars --force
```

The downloader only needs `requests` and works with the system Python. The preparation scripts use the geo environment:

```bash
.venv/bin/python scripts/prepare_hcp.py
```

---

## 9. First outputs already built

| Output | Content |
|---|---|
| `data/interim/hcp_douars.csv` | 3,017 douars with population, age, housing and the six distance columns |
| `data/interim/osm/tth_communes.gpkg` | 146 commune polygons, with province |
| `output/tables/hcp_douars_by_province.csv` | Douars, population, median road and health distances by province |
| `output/maps/tth_communes.png` | Verification map of the 146 communes |
| `output/maps/tth_facilities.png` | Health and education points — shows the urban bias |
| `data/interim/douars_geolocated.parquet` | 3,017 douars with confidence tiers; 1,939 located / 1,078 unlocated, null geometry for the latter (Geo pipeline) |
| `data/interim/douars_access_chefchaouen.parquet` | 792 Chefchaouen douars (580 located / 212 unlocated) with two-leg access, E2SFCA and isolation scores; unlocated rows are blank (Geo pipeline) |
| `data/interim/facilities_tth.parquet` | Fused TTH facility inventory (Geo pipeline) |
| `data/interim/rasters/` | Chefchaouen DEM, slope, cost and access surfaces |

---

## 10. Week 1 data tasks

1. **Crosswalk the 146 OSM communes to HCP commune names and codes.** 140 automatic, 6 manual.
2. **Extract the TTH road and facility layers from the OSM PBF.**
3. **Geolocate the 3,017 douars** with OSM place names + satellite building clusters + desk/satellite checks. Add a confidence tier.
4. **Resolve the facilities**: official list + OSM/healthsites + geocoding, one row per physical facility.
5. **Validate** the HCP distance columns against the first computed access times.
6. **Build the first cost surface** on one pilot province (Chefchaouen or Al Hoceima).

**The first question to answer with data:** does the HCP distance column agree with a terrain-aware walking time? If it does, we have an independent check on the whole access engine. If it does not, we need to understand why before building R1.
