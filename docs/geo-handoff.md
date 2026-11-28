# Geo Lead Handoff — Data, Geolocation, Cost Surface & Team Guidelines

**Author:** Geo Lead  
**Pilot Province:** **Chefchaouen** (accepted in [decisions.md](decisions.md), `D-008`)  
**Status:** Stages 02, 03, 04, and **05 (Access Engine)** are **complete and verified** for the Chefchaouen pilot. Stage 06 (`06_features.py`) and Stage 07 (`07_m1.py`) baseline are complete; see `../m1-baseline.md`.

---

## Review status (2026-11-23)

PR #1 was merged as the **Chefchaouen pilot baseline** after an end-to-end reproduction.

**Matches:** 146 communes, 3,017 douars, 792 Chefchaouen douars (580 located);
classic RAI 91.8%; time-based RAI 77.5% summer / 65.7% winter; Isolation Gap
14.3 / 26.1 pp; +30,009 located people beyond 60 min in winter.

**Fix applied before merge:** `02_boundaries.py` now enriches `hcp_douars.csv` with `commune_code` and `commune_fr` using the verified `"1" + zfill(13)[:7]` formula; `requirements.txt` now includes `rapidfuzz`, `scipy` and `pyarrow`.

**Follow-ups before full TTH:**

1. **Performance:** the road-graph build took **10,418 s (2.9 h)** for Chefchaouen. Optimize the `iterrows`/junction counting and reduce the gateway count before scaling to 3,017 douars.
2. **Validation:** Spearman correlation with HCP distances is **0.24** (paved road) and **0.327** (health). Interpret this before claiming validation.
3. **Geocoding:** Ouezzane is **96% unlocated** (489/509). Outside the pilot, but the limitation must stay visible.
4. **Tests:** add schema smoke tests for stages 02–05.
5. **M1 baseline:** Ridge spatial CV MAE 13.9 min, R² 0.58, conformal 80% interval; see `../m1-baseline.md`.
6. **Desk validation:** high-confidence Isolation Gap 22.7 pp vs 26.1 pp for all located douars; the medium tier has a larger gap (40.5 pp) and the top-20 ranking is now 18/20 stable. See `../desk-validation.md`.
7. **R2 matrix regenerated and validated:** 296,380 rows (511 × 580), no missing; validation gate 0.0023 min vs Stage 05. R2 scenarios in `../r2-scenarios.md`.

---

## 1. Executive Summary of What Is Done

| Stage | Script | Scope | Key Result |
|---|---|---|---|
| **01 — Ingest** | `scripts/download_data.py` | Core data + 233 MB OSM PBF + 8 Copernicus DEM tiles + MSPS/MENPS lists | All raw files downloaded & tracked in `data/raw/MANIFEST.csv` |
| **02 — Boundaries** | `pipelines/02_boundaries.py` | All **146 communes** (8 provinces, TTH) | 100% matched (146 unique OSM polygons, 129 rural + 17 urban) |
| **03 — Geolocation** | `pipelines/03_geolocate.py` | All **3,017 HCP douars** | `1,939` placed (`high`/`medium`, including `149/149` official HCP XY for Tanger-Assilah) + `1,078` `unlocated` (zero fallback) |
| **04 — Cost Surface** | `pipelines/04_cost_surface.py` | **Chefchaouen** pilot (30 m, `EPSG:32630`) | DEM, slope, and 3 seasonal Tobler walking rasters + `580/792` located douars terrain-sampled (`212` `NaN`) |
| **05 — Access Engine** | `pipelines/05_access.py` | **Chefchaouen** pilot (580 located / 792 douars, 1,502 TTH facilities) | Two-leg multimodal walk + road Dijkstra across 5 tiers × 3 seasons, E2SFCA, Isolation Gap & 90 m rasters |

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
* **Visuals:** `output/maps/tth_communes.png` (300 dpi) & `.svg`, `output/maps/tth_facilities.png` & `.svg`

### B. Geolocated Douars (3,017 Douars — Zero Fallback)
* **Files:** `data/interim/douars_geolocated.parquet` (all `3,017` rows, `None` geometry for `unlocated`), `data/interim/douars_geolocated.geojson` (`1,939` located features)
* **Summary Table:** `output/tables/douar_geolocation_summary.csv`
* **Columns:** `douar_code` (str PK), `douar_ar`, `commune_code` (FK), `commune_fr`, `commune_ar`, `province_fr`, `fraction_ar`, `population`, `households`, `dist_paved_road_km`, `dist_health_centre_km`, `confidence` (`high` | `medium` | `unlocated`), `confidence_score` (0.00–1.00), `geolocation_method` (`hcp_official_xy` | `osm_*` | `unlocated`), `matched_osm_id`, `matched_osm_name`, `lat`, `lon`, `geometry` (`EPSG:4326`).
* **Province-Scoped Official XY (`Tanger-Assilah` only):** `data/raw/data_supp/XY_Douars_Tanger Assilah (2) (1).xlsx` provides official HCP coordinates for **`149/149` (100%)** of Tanger-Assilah douars (`hcp_official_xy`); never generalized to other provinces.
* **Chefchaouen Pilot Breakdown (792 douars across 28 communes):**
  * **High confidence (OSM exact/substring match):** `454` (57.3%)
  * **Medium confidence (OSM fuzzy/fraction match):** `126` (15.9%)
  * **Unlocated (zero synthetic fallback — `lat/lon = NaN`):** `212` (26.8%)
* **Visual:** `output/maps/pilot_chefchaouen_douars.png` (300 dpi) & `.svg`

### C. Chefchaouen Cost Surface & Terrain Rasters (`EPSG:32630`, 30 m)
* **Directory:** `data/interim/rasters/`
* **Files:**
  * `chefchaouen_dem_30m.tif` — Elevation in metres (range: `-1.7 m` to `2,151.7 m`, mean `668.9 m`).
  * `chefchaouen_slope.tif` — Slope in rise/run ($\Delta h / \Delta x$).
  * `chefchaouen_cost_summer.tif` — Walking cost in **seconds/metre** (Tobler's function $\times 1.0$).
  * `chefchaouen_cost_winter_moderate.tif` — Walking cost in **s/m** (Tobler $\times 1.5$, plus `+30%` above `1,200 m`).
  * `chefchaouen_cost_winter_severe.tif` — Walking cost in **s/m** (Tobler $\times 2.2$, `+60%` above `1,500 m`, `3x` above `2,000 m`).
  * `chefchaouen_cost_metadata.json` — Shape (`2802 x 3607`), stats, parameters.
* **Sampled Terrain Table:** `data/interim/douars_chefchaouen_terrain.csv` (792 rows: `580` located douars sampled, `212` `unlocated` at `NaN`).
  * *Pilot finding (located douars):* Chefchaouen located douars sit at a median elevation of **639.8 m** with a median slope of **27.0%** (P90 slope: **47.9%**).
* **Visual:** `output/maps/pilot_chefchaouen_cost_surface.png` (300 dpi) & `.svg`

### D. Stage 05 — Access Engine, E2SFCA & Commune Ranking (`Chefchaouen` Pilot)
* **Fused Facility Inventory (`data/interim/facilities_tth.parquet`, `.geojson`):** `1,502` facilities across TTH (`1,282` located, `220` `unlocated` with `geometry = None` — zero commune-centroid fallback; `649` primary schools, `438` collèges, `307` health centres, `108` hospitals).
* **Road Gateway Graph (`data/interim/chefchaouen_gateways.parquet`):** `172,570` connected gateways and `187,916` edges spaced at ≤ 150 m arc-length across the buffered Chefchaouen road network.
* **Per-Douar Two-Leg Access & E2SFCA (`data/interim/douars_access_chefchaouen.parquet`, `.csv`):** All `792` Chefchaouen douars (`580` located with computed travel times; `212` `unlocated` preserved with `NaN` times — zero invented values):
  * `time_{tier}_{season}_min` for all 5 service tiers (`road`, `primary_school`, `college`, `health_centre`, `hospital`) × 3 seasons (`summer`, `winter_moderate`, `winter_severe`), plus `leg1_walk_health_*`, `leg2_drive_health_*`, and `winter_penalty_health_min`.
  * `e2sfca_health_summer`, `e2sfca_health_winter_moderate`, `e2sfca_primary_school_summer` (capacity-weighted access per 10,000 residents).
  * `rai_classic_flag`, `rai_time_summer_flag`, `rai_time_winter_moderate_flag`, `isolation_score_{season}` (0–100), `isolated_flag_{season}`, and `reason_codes_winter`.
* **Commune Priority Ranking (`data/interim/communes_access_chefchaouen.csv`, `output/tables/chefchaouen_commune_ranking.csv`):** Population-weighted aggregation across the located douars of Chefchaouen's rural communes.
* **Continuous 90 m Health Rasters & Metadata:** `data/interim/rasters/chefchaouen_access_health_summer.tif`, `chefchaouen_access_health_winter_moderate.tif`, and `chefchaouen_access_metadata.json`.
* **Visual:** `output/maps/pilot_chefchaouen_access.png` (300 dpi) & `.svg`
* **Headline Chefchaouen Pilot Metrics (computed over `580/792` located douars = `263,831/349,519` residents [`75.5%`]; Quality Gates: NaN `PASS`, Unlocated Stays NaN `PASS`, Bounds `PASS`, Season Monotonicity `PASS`):**
  * **Classic RAI (≤ 2 km to paved road):** `91.8%`
  * **Time-Based RAI (≤ 30 min walk to paved road):** `77.5%` (Summer) → `65.7%` (Winter Moderate)
  * **Isolation Gap:** **14.3 percentage points** (Summer) and **26.1 percentage points** (Winter Moderate) — peaking at **56.9 pp** in *Ouaouzgane*, **55.2 pp** in *Amtar*, and **47.6 pp** in *Bni Smih*.
  * **Health Centre Access (> 60 min):** `8,525` residents in Summer → `38,534` residents in Winter Moderate (**+30,009 residents** pushed beyond 1 hour by winter conditions).
  * **Top 5 Priority Communes (Winter Isolation Score):** `#1 Bni Smih (29.3)`, `#2 Amtar (24.5)`, `#3 Ouaouzgane (23.0)`, `#4 M'tioua (21.3)`, `#5 Tizgane (17.7)`.

### E. Stage 05b — Site × Douar Matrix & Road Edges (for M2/R2)
* **Script:** `pipelines/05b_site_matrix.py` (uses the exact Stage 05 two-leg Tobler walk + road Dijkstra engine).
* **Option A — Site × Douar Matrix (`data/interim/chefchaouen_site_douar_times.parquet`):**
  * `296,380` rows (`511` candidate sites `M2-0001`..`M2-0511` × `580` located Chefchaouen douars; `212` `unlocated` excluded), **0 nulls**, `time_winter_min >= time_summer_min` everywhere.
  * **Columns:** `site_id` (str), `douar_code` (str), `time_winter_min` (float64, health-centre tier under `winter_moderate`), `time_summer_min` (float64).
  * **Metadata:** `data/interim/chefchaouen_site_douar_times_metadata.json` (`label`: `"decision-grade (Stage 05 network)"`).
* **Option B — Directed Road-Graph Edges (`data/interim/chefchaouen_road_edges.parquet`):**
  * `375,832` directed edges (`u`, `v` in `0..172,569`, bridge connectors included).
  * **Columns:** `u` (int32), `v` (int32), `length_m`, `speed_kmh`, `is_paved` (bool), `elevation_m`, `time_summer_min`, `time_winter_moderate_min`, `time_winter_severe_min`.
* **Validation Gate (against `douars_access_chefchaouen.parquet` across `91` located health centres × `580` located douars):**
  * Summer abs diff: median `0.00251 min`, max `0.00497 min`.
  * Winter Moderate abs diff: median `0.00225 min`, max `0.00498 min`.
* **Rerunning & Speed:**
  * Run `python pipelines/05b_site_matrix.py --sites <file>` (accepts `.parquet` or `.csv` with `site_id`, `lon`, `lat`).
  * Pass `--skip-graph-rebuild` to reconstruct the sparse graphs from `chefchaouen_road_edges.parquet` instead of re-reading `morocco-latest.osm.pbf`.
  * **Pitfall:** When rebuilding sparse graphs directly from `chefchaouen_road_edges.parquet`, you must use `scipy.sparse.csr_matrix((w, (u, v)), shape=(n_nodes, n_nodes))` (which sums duplicate edges identically to Stage 05) to reproduce exact travel times.

### F. Stage 05c — Site Constraints, Official 151 Schools & Health Capacity
* **Script:** `pipelines/05c_constraints_and_official_schools.py`
* **Full Details:** See [geo-constraints-schools-capacity.md](geo-constraints-schools-capacity.md) for methods, safeguards, validation gate (`0.0026–0.0027 min` median diff), and known baseline duplicates; see [ml-audit-zero-fallback-handoff.md](ml-audit-zero-fallback-handoff.md) for the ML/Platform zero-fallback handoff.
* **Outputs in `data/interim/`:**
  * `candidate_sites_constraints_chefchaouen.csv` + `candidate_sites_constraints_README.md` (`511` rows, protected area / forest / river proxies + JRC CEMS-GLOFAS 100yr [`17` sites] and 500yr [`18` sites] flood flags)
  * `chefchaouen_constraints.gpkg` (`protected_areas`, `forest`, `rivers` in `EPSG:4326`)
  * `primary_schools_official_chefchaouen.csv` (`151` official MENPS schools: `132` high, `10` medium, `9` `unlocated` at `NaN`; capacity columns blank)
  * `douars_access_chefchaouen_official_schools.parquet` (`792` rows: `580` located across 3 seasons + `212` `unlocated` at `NaN` using the Stage 05 engine)
  * `health_facility_capacity_chefchaouen.csv` + `health_capacity_category_mapping.csv` (`73` facilities with official MSPS categories & `12` flagged duplicates; beds/staff blank)

---

## 4. Guidelines for Each Team Role (What To Do Next)

### 1. Platform Lead (PostGIS, API & Full-Region Scale)
* **Load Stage 05 into PostGIS:** Ingest `tth_communes.gpkg`, `facilities_tth.parquet`, `douars_geolocated.parquet`, `douars_access_chefchaouen.parquet`, and `communes_access_chefchaouen.csv` into PostGIS and expose `/api/v1/douars` and `/api/v1/communes` endpoints in FastAPI.
* **Reproducibility & CI:** Run `download_data.py --tier core` and Stages `02_boundaries.py` → `05_access.py --province Chefchaouen` in CI/Docker to verify end-to-end parity.
* **Next Pairing with Geo (optional scale-up):** Run `04_cost_surface.py` and `05_access.py` across the remaining 7 provinces once `M1`/`R1` works cleanly on the Chefchaouen pilot.

### 2. ML & Optimization Lead
* **Build Stage 06 (`06_features.py`) & M1 (`07_m1.py`) directly on `douars_access_chefchaouen.parquet`:**
  * You now have the complete weak-supervision access targets (`time_*_min`, `e2sfca_*`, `isolation_score_*`) alongside `douars_chefchaouen_terrain.csv` and `hcp_douars.csv`.
  * Compute neighborhood spatial context features (`population within 5/10/15 km`, neighbor isolation) in `EPSG:32630`.
* **Leakage & Sensitivity Rules:** Exclude GIS access time columns when training M1 to predict access time (or train as a residual model), use commune-level spatial block CV, and keep `confidence` (`high`/`medium`/`unlocated`) visible for `High only vs All` sensitivity checks.
* **Siting & Optimization (`08_sites.py`, `09_optimize.py`):** Use `facilities_tth.parquet` as existing supply and `chefchaouen_gateways.parquet` + `time_health_centre_*` as baseline coverage when running MCLP / p-median.

### 3. Product & Frontend Lead
* **Map & Dashboard Prototyping:** Load `tth_communes.geojson`, `facilities_tth.geojson`, `douars_access_chefchaouen.csv`, and `chefchaouen_commune_ranking.csv` directly into **MapLibre GL** and charts.
* **Visual Confidence Rule (Ethics / Section 12):** Style `high` confidence douars as solid points and `unlocated` douars in a separate **“no coordinates”** panel; never place them at (0, 0).
* **Pitch & Slides (Ready Headline Story):** Embed `output/maps/pilot_chefchaouen_access.png` and lead with the Chefchaouen finding:
  * *"Classic distance says 91.8% of located Chefchaouen is accessible, while time-based winter access drops to 65.7% (a 26.1 pp Isolation Gap). In Amtar, classic RAI claims 100% access while winter time-based RAI is 37.8%—and 30,009 located people lose 60-minute access to a health centre when winter hits."*

---

## 5. How Teammates Should Get the Data (Run Scripts vs. Share Files)

* **Standard Rule (Reproducibility):** Teammates should **not** commit `data/raw/` or `data/interim/` to Git. Everyone runs:
  ```bash
  python scripts/download_data.py --tier core
  python scripts/prepare_hcp.py   # or skip maps and run pipeline directly:
  python pipelines/02_boundaries.py
  python pipelines/03_geolocate.py
  python pipelines/04_cost_surface.py --province Chefchaouen
  python pipelines/05_access.py --province Chefchaouen
  ```
* **Fast-Track for Hackathon Speed:** If you are sharing `data/` directly (e.g., via Google Drive) so teammates skip downloading and running Stages 02–05, make sure the archive includes `data/interim/` (`douars_access_chefchaouen.parquet`, `communes_access_chefchaouen.csv`, `facilities_tth.geojson`, `tth_communes.geojson`, `douars_geolocated.parquet`). Only **Platform** and **Geo** need `data/raw/` (`morocco-latest.osm.pbf` + `dem/`) to re-run or scale the GIS pipeline across the remaining 7 provinces.

---

## 6. Security, Cryptographic Integrity & Read-Only Geo Audit

* **Module:** `src/rifaccess/integrity.py` (strictly **read-only** — never modifies, clips, or imputes any dataset; raises `DataIntegrityError` on any violation).
* **Cryptographic Raw Verification (`verify_raw_integrity`):**
  * Streaming SHA-256 and exact byte-size checks against `data/raw/MANIFEST.csv` and local git-ignored `data/raw/data_supp/MANIFEST_LOCAL.csv` (4 deduplicated HCP supplementary workbooks + authorized local Geofabrik `morocco-latest.osm.pbf` snapshot).
  * Rejects single-byte tampering (`HASH_MISMATCH` / `SIZE_MISMATCH`) and missing required Geo raw inputs.
* **Path-Traversal Defense (`safe_path_under`):** Blocks `..` segments, null bytes (`\x00`), and any path escaping `data/raw/`.
* **Read-Only Interim & Zero-Fallback Audit (`validate_geo_interim_outputs`):**
  * Enforces TTH bounds (`lon ∈ [-6.6, -3.6]`, `lat ∈ [34.4, 36.0]`), rejects Null-Island `(0.0, 0.0)` and half-null coordinates, and requires `unlocated` rows to keep `NaN`/`None` coordinates and `NaN` travel times.
  * Rejects banned fallback methods (`commune_interior_fallback`, `commune_centroid`, `dummy`, `synthetic`, etc.) and `"low"` confidence, enforces primary-key uniqueness, seasonal monotonicity (`winter_severe >= winter_moderate >= summer`), `Tanger-Assilah`-only scoping for `hcp_official_xy`, and exact `site_id` parity with `output/tables/m2_suitability_sites.csv` (`511` sites).
* **CLI & Tests:**
  * Run `python scripts/check_data.py --verify-sha256 --verify-interim` (`25` raw files `VERIFIED`, `9` Geo interim datasets `PASSED`).
  * Run `python -m pytest tests/test_integrity.py -v` (`7` unit & live integrity tests).
