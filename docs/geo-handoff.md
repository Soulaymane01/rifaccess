# Geo Lead Handoff — Data, Geolocation, Cost Surface & Team Guidelines

**Author:** Geo Lead  
**Pilot Province:** **Chefchaouen** (accepted in [decisions.md](decisions.md), `D-008`)  
**Status:** Stages 02, 03, and 04 are **complete and verified**. Stage 05 (Access Engine) is next (pairing **Geo + Platform**).

---

## 1. Executive Summary of What Is Done

| Stage | Script | Scope | Key Result |
|---|---|---|---|
| **01 — Ingest** | `scripts/download_data.py` | Core data + 233 MB OSM PBF + 8 Copernicus DEM tiles | All raw files downloaded & tracked in `data/raw/MANIFEST.csv` |
| **02 — Boundaries** | `pipelines/02_boundaries.py` | All **146 communes** (8 provinces, TTH) | 100% matched (146 unique OSM polygons, 129 rural + 17 urban) |
| **03 — Geolocation** | `pipelines/03_geolocate.py` | All **3,017 HCP douars** | All 3,017 placed with `high` / `medium` / `low` confidence tiers |
| **04 — Cost Surface** | `pipelines/04_cost_surface.py` | **Chefchaouen** pilot (30 m, `EPSG:32630`) | DEM, slope, and 3 seasonal Tobler walking rasters + 792 douars terrain-sampled |

---

## 2. Key Technical Findings & CRS Standards

1. **Coordinate Reference Systems (`D-005`):**
   - **Storage / Web Maps / GeoJSON:** `EPSG:4326` (WGS 84 lat/lon).
   - **Metric Computation (buffers, slope, raster cost, distance):** `EPSG:32630` (UTM Zone 30N, metres).
2. **HCP Code Formula (100% Exact Join):**
   - Every 12/13-digit `douar_code` in HCP RGPH 2024 embeds its official 8-digit `commune_code`:
     ```python
     commune_code = "1" + str(douar_code).zfill(13)[:7]
     ```
   - This links all **3,017 douars** directly to the **129 rural communes** with zero name-join ambiguity.
   - Always read `commune_code` and `douar_code` as **strings** (`dtype=str`), never integers, to preserve key integrity.
3. **OSM Transliteration Overrides (6 Communes):**
   - `15710301` (*Ain Lahsan*) → OSM `2563431` (*Aïn Lahcen*)
   - `13310701` (*Boujedyane*) → OSM `2563446` (*Boujediane*)
   - `10511311` (*Chakrane*) → OSM `2440971` (*Chakran*)
   - `10510707` (*Bni Bchir*) → OSM `2507406` (*Beni Bechir*)
   - `11510313` (*Iounane*) → OSM `2563397` (*Younane*)
   - `11510605` (*Bni Ahmed Cherqia*) → OSM `2563411` (*Bni Ahmed Charqia*)
4. **Windows PostGIS `PROJ_LIB` Note:**
   - If PostgreSQL/PostGIS is installed locally, its system `PROJ_LIB` environment variable can conflict with `rasterio`. `pipelines/04_cost_surface.py` automatically clears `PROJ_LIB`/`PROJ_DATA` at runtime before importing `rasterio`.

---

## 3. Output Artifacts & Schemas (For Downstream Roles)

> **Note:** `data/raw/` and `data/interim/` are `.gitignore`d (standard practice for large files). Verification maps in `output/maps/` and pipeline scripts in `pipelines/` are tracked in Git.

### A. Communes Layer (146 Communes)
* **Files:** `data/interim/osm/tth_communes.gpkg`, `data/interim/osm/tth_communes.geojson`, `data/interim/tth_communes.csv`
* **Columns:** `commune_code` (str PK), `commune_name_fr`, `commune_name_ar`, `province`, `population_2024`, `rural_population_2024`, `commune_type` (`rural` | `urban`), `osm_id`, `osm_name`, `match_score`, `geometry` (`EPSG:4326`).
* **Visual:** `output/maps/tth_communes.png`

### B. Geolocated Douars (3,017 Douars)
* **Files:** `data/interim/douars_geolocated.parquet`, `data/interim/douars_geolocated.geojson`
* **Summary Table:** `output/tables/douar_geolocation_summary.csv`
* **Columns:** `douar_code` (str PK), `douar_ar`, `commune_code` (FK), `commune_fr`, `commune_ar`, `province_fr`, `fraction_ar`, `population`, `households`, `dist_paved_road_km`, `dist_health_centre_km`, `confidence` (`high` | `medium` | `low`), `confidence_score` (0.40–1.00), `geolocation_method`, `matched_osm_id`, `matched_osm_name`, `lat`, `lon`, `geometry` (`EPSG:4326`).
* **Chefchaouen Pilot Breakdown (792 douars across 28 communes):**
  * **High confidence (OSM exact/substring match):** `454` (57.3%)
  * **Medium confidence (OSM fuzzy/fraction match):** `126` (15.9%)
  * **Low confidence (bounded commune fallback):** `212` (26.8%)
* **Visual:** `output/maps/pilot_chefchaouen_douars.png`

### C. Chefchaouen Cost Surface & Terrain Rasters (`EPSG:32630`, 30 m)
* **Directory:** `data/interim/rasters/`
* **Files:**
  * `chefchaouen_dem_30m.tif` — Elevation in metres (range: `-1.7 m` to `2,151.7 m`, mean `668.9 m`).
  * `chefchaouen_slope.tif` — Slope in rise/run ($\Delta h / \Delta x$).
  * `chefchaouen_cost_summer.tif` — Walking cost in **seconds/metre** (Tobler's function $\times 1.0$).
  * `chefchaouen_cost_winter_moderate.tif` — Walking cost in **s/m** (Tobler $\times 1.5$, plus `+30%` above `1,200 m`).
  * `chefchaouen_cost_winter_severe.tif` — Walking cost in **s/m** (Tobler $\times 2.2$, `+60%` above `1,500 m`, `3x` above `2,000 m`).
  * `chefchaouen_cost_metadata.json` — Shape (`2802 x 3607`), stats, parameters.
* **Sampled Terrain Table:** `data/interim/douars_chefchaouen_terrain.csv` (792 rows with `elevation_m`, `slope_rise_run`, `slope_pct`, `cost_summer_spm`, `cost_winter_mod_spm`, `cost_winter_sev_spm`, `walk_speed_summer_kmh`).
  * *Pilot finding:* Chefchaouen douars sit at a median elevation of **647.3 m** with a median slope of **28.4%** (P90 slope: **52.1%**).
* **Visual:** `output/maps/pilot_chefchaouen_cost_surface.png`

---

## 4. Guidelines for Each Team Role (What To Do Next)

### 1. Platform Lead (Pairing with Geo on Stage 05)
* **Immediate action:** Run the reproducible pipeline locally (`download_data.py` → `02_boundaries.py` → `03_geolocate.py` → `04_cost_surface.py`) to verify environment parity, and load `tth_communes.gpkg` + `douars_geolocated.parquet` into **PostGIS**.
* **Facility Geocoding (`Stage 05` prep):** Fuse the official Ministry lists (`hospitals_2025.xlsx`, `essp_2025.xlsx`, `primary_schools_2026.xlsx`, `colleges_2026.xlsx`) with `hotosm_mar_health_facilities.parquet` / `hotosm_mar_education_facilities.parquet` and `healthsites_ma.csv` so Stage 05 has verified facility coordinates for Chefchaouen.
* **Pair with Geo on `05_access.py`:** Build the drivable OSM road graph (filter `highway` classes + unpaved penalties) and connect the 792 douars via $k$-nearest gateways (`gateways_k: 8` in `config/parameters.yml`) to compute Leg 1 (walk) + Leg 2 (drive) times.

### 2. ML & Optimization Lead
* **Use Geo outputs now (do not wait for Stage 05 to start contracts & feature engineering):**
  * Read `data/interim/douars_geolocated.parquet` (all 3,017 douars) and `data/interim/douars_chefchaouen_terrain.csv` (792 pilot douars with elevation/slope/walking friction).
  * Start building `06_features.py`: compute spatial context features (`population within 5/10/15 km`, neighbor density) from `lat`/`lon` in `EPSG:32630`, and join vulnerability indicators from `hcp_douars.csv`.
* **Validation Baseline:** Use `dist_paved_road_km` and `dist_health_centre_km` in `douars_geolocated.parquet` as your external check against Stage 05's modeled travel times. Remember `D-003`: ~19.5% of small douars (<30 households) have missing HCP distance values—do not drop them; flag them.
* **Confidence Handling:** Include `confidence` (`high`/`medium`/`low`) and `confidence_score` in your `R1` JSON contract and keep low-confidence douars visible in sensitivity checks (`High only vs All`).

### 3. Product & Frontend Lead
* **Mock & Prototype Immediately:** Use `data/interim/osm/tth_communes.geojson` and `data/interim/douars_geolocated.geojson` directly in **MapLibre GL** to render the Chefchaouen pilot map!
* **Visual Confidence Rule (Ethics / Section 12):** Style `high` confidence douars as solid points and `low` confidence douars as **hollow/muted points** so the jury sees honest spatial uncertainty.
* **Pitch & Slides:** Use our Chefchaouen pilot stats and maps (`output/maps/pilot_chefchaouen_douars.png`, `output/maps/pilot_chefchaouen_cost_surface.png`):
  * *"792 douars, 28 communes, median slope 28.4% (P90: 52.1%), median health distance 9.1 km (P90: 20.5 km)."*

---

## 5. How Teammates Should Get the Data (Run Scripts vs. Share Files)

* **Standard Rule (Reproducibility):** Teammates should **not** commit `data/raw/` or `data/interim/` to Git. Everyone runs:
  ```bash
  python scripts/download_data.py --tier core
  python scripts/prepare_hcp.py   # or skip maps and run pipeline directly:
  python pipelines/02_boundaries.py
  python pipelines/03_geolocate.py
  python pipelines/04_cost_surface.py --province Chefchaouen
  ```
* **Fast-Track for Hackathon Speed:** Downloading the OSM PBF (233.4 MB) + Copernicus DEM tiles (207.4 MB) + running Stages 02–04 takes ~10–15 minutes per person. To save time for **Product** and **ML** today:
  * **Share only the lightweight vector & tabular outputs (~5.8 MB total, < 2 MB zipped)** via Discord/WhatsApp/Drive:
    * `data/interim/osm/tth_communes.geojson` (1.4 MB) & `tth_communes.gpkg` (1.0 MB)
    * `data/interim/douars_geolocated.geojson` (2.0 MB) & `douars_geolocated.parquet` (279 KB)
    * `data/interim/douars_chefchaouen_terrain.csv` (218 KB) & `hcp_douars.csv` (958 KB)
  * Do **not** send the five `.tif` rasters (~101 MB total) to **Product** or **ML** unless they explicitly ask for them—they only need the vectors and CSV/Parquet tables.
  * Only **Platform** needs to run `python scripts/download_data.py --tier core` and Stages 02–04 locally so they can pair with you on Stage 05 (`05_access.py`), load PostGIS, and verify CI reproducibility.
