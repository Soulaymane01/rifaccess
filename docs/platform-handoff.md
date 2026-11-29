# Platform & Backend Handoff — PostGIS, FastAPI, Docker & Regional M1

**Author:** Taha (Platform & Backend Lead)  
**Status:** Complete & verified against running Docker stack (`rifaccess_postgis` + `rifaccess_api`)  
**Audience:** Rim (Product / Frontend), Soulaymane (ML / Team Lead), Mohamed (Geo Lead)

---

## 1. What Was Built (Executive Summary)

The Platform layer turns the Geo and ML pipeline outputs into a **reproducible, containerized backend**:

| Component | File(s) | Purpose |
|---|---|---|
| **Docker Stack** | `Dockerfile`, `docker-compose.yml`, `.dockerignore` | Runs PostGIS (`16-3.4` on port `5433`) and FastAPI (`8000`) |
| **PostGIS Loader** | `scripts/01_load_postgis.py` | Idempotent ingestion of TTH master layers, regional M1, and `output/handoff/` |
| **REST API** | `api/main.py`, `api/routers/`, `api/schemas/` | GeoJSON + JSON endpoints for R1 diagnostics, R2 plans, facilities, and licensing |
| **On-Demand Solver** | `api/routers/scenarios.py` (`POST /api/v1/scenarios/solve`) | Live OR-Tools CP-SAT MCLP optimization (strictly enforces `D-017`) |
| **Regional M1 Inference** | `scripts/14_m1_regional_predict.py` | Extends M1 travel-time predictions to all **3,017 TTH douars** (8 provinces) |
| **Test Suite** | `tests/test_api.py`, `tests/test_postgis.py` | Integration tests for API contracts, PostGIS spatial queries, and D-017/D-021 guards |

---

## 2. Quick Start (Running the Backend)

```bash
# 1. Start PostGIS (port 5433) and FastAPI (port 8000)
docker compose up -d

# 2. Load data into PostGIS (uses the Python 3.11 .venv)
make db-load

# 3. Verify table counts
make db-check
```

> `POST /api/v1/scenarios/solve` reads the Stage 05 matrix and candidate sites
> from `data/` and `output/`. The API container mounts both read-only; without
> them it returns a clear 503 rather than substituting straight-line times.

Once running:
- **Swagger UI (interactive testing):** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
- **PostGIS connection (DBeaver / psql):** `postgresql://rifaccess:rifaccess@localhost:5433/rifaccess`

> **Note:** Port `5433` is used on the host to avoid colliding with any local PostgreSQL installation on `5432`. Inside the Docker network, the API connects to `postgis:5432`. Override anytime via the `RIFACCESS_DB` environment variable.

---

## 3. PostGIS Database Schema

All geometries are stored in **`EPSG:4326`** (`D-005`) with GIST spatial indices. Primary keys `douar_code` (13-digit zero-padded string) and `commune_code` are always stored as **text** (`D-002`), never integers.

| Table | Source | Rows | Notes |
|---|---|---:|---|
| `tth_communes` | `data/interim/osm/tth_communes.gpkg` | 146 | All TTH communes (8 provinces), polygon geometry |
| `facilities_tth` | `data/interim/facilities_tth.parquet` | 1,521 | Fused MSPS + OSM + Healthsites facilities (`D-004`) |
| `douars_geolocated` | `data/interim/douars_geolocated.parquet` | 3,017 | All TTH douars with `confidence` (`high`/`medium`/`unlocated`) and nullable geometry |
| `r1_m1` | `output/tables/m1_predictions.csv` | 792 | Chefchaouen M1 CV predictions; 212 rows are null (unlocated) |
| `r1_m1_tth` | `output/tables/m1_predictions_tth.csv` | 3,017 | Stage 14 regional M1 predictions across all 8 provinces |
| `r1_villages` | `output/handoff/r1_villages.csv` | 792 | Chefchaouen R1 diagnosis: GIS times, old score, **EARI**, service bundle, ABI, primary-age demand, health + school equity flags |
| `r1_communes` | `output/handoff/r1_communes.csv` | 27 | Chefchaouen commune-level R1 summary & priority rank |
| `r2_plans` | `output/handoff/r2_plans.csv` | 27 | Precomputed R2 plans (`demand_confidence = all`, `equity_group = vulnerability_intersection_eari`) |
| `r2_sites` | `output/handoff/r2_sites.csv` | 54 | Selected sites + Stage 05c constraint audit flags |
| `school_plans` | `output/handoff/school_plans.csv` | 27 | Primary-school scenarios (`equity_group = primary_age_intersection_school_eari`) |
| `school_sites` | `output/handoff/school_sites.csv` | 54 | Selected school sites + constraint audit flags |

### Key Design Rule: Regional Scope Preserved (`D-021`)
The ML handoff (`output/handoff/`) covers only the **792 Chefchaouen pilot douars**. The API **never replaces** the 3,017 TTH douars with the 792-row handoff; instead, `/douars` and `/villages` query `douars_geolocated` (3,017) and `LEFT JOIN` `r1_villages`, `r1_m1_tth`, and `r1_m1`:
- **Chefchaouen douars (792):** The 580 located rows receive Stage 05 GIS
  travel times, isolation scores, `reasons_winter` and M1 predictions. The 212
  unlocated rows appear with null geometry and blank access/EARI/ABI fields.
- **Non-Chefchaouen douars (2,225):** Have `time_health_winter_min: null` (no GIS routing yet) while still exposing `confidence`, `population`, and **regional M1 surrogate predictions** (`r1.m1_pred_cv`, 80% conformal interval).

---

## 4. API Endpoints Reference (for Frontend / Rim)

All endpoints are served under `/api/v1` (with `/villages` also exposed at root for handoff compatibility).

### Metadata & Licensing
- **`GET /api/v1/health`** — Returns DB connection status, PostGIS version, and row counts for core tables.
- **`GET /api/v1/methodology`** — Returns `config/parameters.yml` thresholds, seasonal multipliers, isolation weights, and **O-08 licensing attributions** (OSM ODbL, HCP RGPH 2024, Healthsites.io, HDX COD-AB, Copernicus GLO-30).

### Villages / Douars (R1)
- **`GET /api/v1/douars`** (alias: **`GET /api/v1/villages`**)
  - Query params: `province`, `commune_code`, `confidence` (`high`/`medium`/`unlocated`), `has_r1` (`true`/`false`), `limit` (1–3500), `offset`.
  - Returns a GeoJSON `FeatureCollection` of Point features. Each property includes the old `isolation_score_winter`, the display/priority `eari`, `service_bundle` (0–5), `equity_intersection`, and `abi_total`.
  - Always preserves `confidence` and `confidence_score` so the frontend can style unlocated douars distinctly (null geometry, no access values).
- **`GET /api/v1/douars/{douar_code}`** (alias: **`GET /api/v1/villages/{douar_code}`**)
  - Accepts padded (`0115103031001`) or unpadded codes; returns full GeoJSON `Feature` + `r1` block.

### Communes & Facilities
- **`GET /api/v1/communes`** — Query param: `province`, `limit`, `offset`. Returns Polygon/MultiPolygon GeoJSON `FeatureCollection` enriched with `r1_communes` metrics (`pct_covered_60_winter`, `population_beyond_60_winter`, `r1_priority_rank`).
- **`GET /api/v1/communes/{commune_code}`** — Single commune GeoJSON `Feature`.
- **`GET /api/v1/facilities`** — Query params: `type` (`health_centre`, `hospital`, `primary_school`, `college`), `province`, `limit`, `offset`.
- **`GET /api/v1/facilities/{facility_id}`** — Single facility GeoJSON `Feature`.

### Scenarios & Optimization (R2)
- **`GET /api/v1/scenarios`** — Query params: `budget_mad`, `threshold_min` (`60`, `90`, `120`), `objective` (`efficient`, `balanced`, `equity_first`), `province`. Returns the 27 precomputed R2 plans; each includes `demand_confidence` and `equity_group`. The `most_vulnerable_*` metrics refer to the **vulnerability ∩ EARI** group.
- **`GET /api/v1/scenarios/{plan_id}`** — Returns plan metrics + GeoJSON `Point` features for all selected facility sites (e.g. `balanced_8M_60min`), including `constraint_status`, protected/forest/flood flags and `dist_river_m`.
- **`GET /api/v1/school-scenarios`** — Returns the 27 primary-school plans; filters: `budget_mad` (`2/4/6M`), `threshold_min` (`15/30/45`), `objective`, `province`, `demand_confidence`.
- **`GET /api/v1/school-scenarios/{plan_id}`** — School plan metrics + GeoJSON selected sites (e.g. `balanced_4M_30min`), including the school `equity_group` and constraint audit flags.
- **`POST /api/v1/scenarios/solve`** — Runs `rifaccess.optimize.solve_mclp` (OR-Tools CP-SAT) on demand.
  - Request body: `{ "budget_mad": 8000000, "threshold_min": 60, "objective": "balanced", "max_per_commune": 1, "high_confidence_only": false }`
  - **D-017 Guard:** Requires `data/interim/chefchaouen_site_douar_times.parquet` (Stage 05b matrix). If that gitignored file is not present on disk, the endpoint returns **HTTP 503** with a clear message rather than silently substituting Euclidean distances.
  - **D-019 Guard:** Does not filter candidate sites by M2 suitability score.

### RAG assistant (separate service)

A separate read-only assistant answers planner questions over the same PostGIS
tables. It does **not** replace the dashboard or the main API.

- **Default port:** `8001`; tested on `8002` (8001 is occupied by another local app).
- **Base path:** `/api/v1`
- **JSON:** `POST /api/v1/chat` — answer, sources, facts, `map_focus`, `suggestions`
- **SSE:** `POST /api/v1/chat/stream` — `meta`, `token`, `replace`, `done`, `error`
- **Health:** `GET /api/v1/health` — PostGIS/Ollama/index/session status
- **Questions:** `GET /api/v1/rag/questions` — 32-question evaluation set
- **Session reset:** `DELETE /api/v1/rag/sessions/{session_id}`

Key rules for the frontend:

1. The chat UI should consume `POST /chat/stream` with `fetch` (not
   `EventSource`, which only supports GET).
2. Render `token` events incrementally, but use `done.answer` as the
   authoritative final text (it may follow a `replace`).
3. Use `map_focus.douar_codes`, `commune_codes` and `site_ids` to drive
   MapLibre; use `suggestions` for follow-up chips.
4. Numeric answers are deterministic; `llm_used: false` is expected for counts,
   profiles and scenarios.
5. The RAG service has no auth or rate limiting; keep it on localhost/trusted
   networks.

Full docs: [rag-backend.md](rag-backend.md), [rag-api.md](rag-api.md),
[rag-operations.md](rag-operations.md), [rag-evaluation.md](rag-evaluation.md),
[rag-development.md](rag-development.md), [rag-data-contract.md](rag-data-contract.md).

---

## 5. Regional M1 Inference (`scripts/14_m1_regional_predict.py`)

To support predictions across the **entire Tanger-Tétouan-Al Hoceima region** (not only Chefchaouen):
1. Trains Ridge(alpha=10) on the 580 located Chefchaouen Stage 05 labels using only non-leaking features available region-wide (demographics, spatial population context within 5/10/15 km via `cKDTree`, commune area/centroid distance, HCP paved/carrossable-road distance, geolocation confidence).
2. Evaluates with **5-fold Spatial `GroupKFold` by commune** (`D-011`) and computes a conformal 80% interval pad on out-of-fold residuals (`MAE = 23.15 min`, `80% coverage = 80.1%`).
   - **Caveat:** the regional model is an extrapolation. Spatial CV on the 580
     located pilot douars gives **R² 0.035**, **MAE 21.1 min** and **Spearman
     0.274**; the interval coverage is 81%. The ranking outside Chefchaouen is
     weak. Use regional `m1_pred_cv` as a **screening surrogate only**, never as
     a substitute for Stage 05 routing. The 1,078 unlocated TTH douars have null
     predictions.
3. Preserves honest out-of-fold CV predictions for Chefchaouen training rows and runs inference for all remaining TTH douars (`3,017` rows across 8 provinces), writing `output/tables/m1_predictions_tth.csv`.

---

## 6. Verification & Tests

Run the full automated test suite:
```bash
.venv/bin/pytest -v
```
Current status with PostGIS running: **73 passed, 1 skipped**. The single skip is the expected missing-matrix 503 test because `chefchaouen_site_douar_times.parquet` is present; `test_scenarios_solve_valid` exercises the live solve. Without a DB, the suite is **36 passed, 37 skipped**.

---

## 7. Remaining Optional / External Dependencies

- **Live `POST /scenarios/solve` execution:** Drop Geo's `chefchaouen_site_douar_times.parquet` into `data/interim/` and the endpoint immediately switches from `503` to `200`.
- **Full-TTH GIS routing (`D-010`):** `pipelines/05_access.py` optimization is an accepted follow-up; not required for the Chefchaouen + regional M1 demo.
- **PMTiles (`scripts/generate_tiles.py`) & Convoy R3 (`D-001`):** Optional add-ons if requested by Product.

---

## 8. Guidelines & Integration Rules for Other Roles

### For Rim (Product & Frontend Lead — MapLibre Dashboard)
Since the frontend dashboard is still being integrated, follow these rules when wiring it to the API:

1. **IDs are always strings (`D-002`):** Never parse `douar_code` or `commune_code` as integers in JavaScript/TypeScript. Leading zeros are significant (e.g. `"0510301201001"`).
2. **Coordinates are MapLibre-ready (`D-005`):** All GeoJSON endpoints (`/douars`, `/villages`, `/communes`, `/facilities`, `/scenarios/{plan_id}`) return `EPSG:4326` `[lon, lat]` coordinates directly consumable by MapLibre GL JS.
3. **Never hide geolocation uncertainty:** Always read `properties.confidence`
   (`"high" | "medium" | "unlocated"`) and `properties.confidence_score`. The
   `unlocated` tier has `geometry = null`, `lat = null`, `lon = null` and blank
   access/EARI fields. Do not place it on the map at (0, 0); list it in a
   separate “no coordinates” panel. Show the confidence tier in the village
   detail card — especially outside Chefchaouen.
4. **Distinguish GIS-observed vs. M1-predicted access times:**
   - When `properties.time_health_winter_min !== null` (Chefchaouen pilot), display it as **GIS-observed travel time** alongside `isolation_score_winter` and `reasons_winter`.
   - When `properties.time_health_winter_min === null` (other 7 TTH provinces), fall back to `properties.r1.m1_pred_cv` and label it clearly as **Model-predicted (M1 surrogate)** with its 80% uncertainty interval (`[r1.m1_q10_cv, r1.m1_q90_cv]`).
   - Use `properties.r1.prediction_source`: `stage05_gis` is observed network access; `regional_m1_surrogate` is screening-only extrapolation (R² 0.038 outside the pilot). Never style them the same.
   - Show `properties.eari` as the **priority/display index** and keep `properties.isolation_score_winter` as the old reference. Show `properties.service_bundle` (0–5) and `properties.equity_intersection` for health targeting. `properties.abi_total` is an illustrative burden, not a measurement.
   - Show `properties.school_eari` and `properties.school_equity_intersection` for the school view; use `nearest_primary_school_id/name` to explain the official-school baseline.
5. **Scenario Explorer (`R2`) & `503` handling:**
   - Use `GET /api/v1/scenarios` and `GET /api/v1/scenarios/{plan_id}` for the **27 precomputed health plans**; use `/api/v1/school-scenarios` for the 27 school plans.
   - Show `constraint_status` on selected sites. Protected-area / 100-year-flood sites are already excluded; forest, river proximity and 500-year flood are warnings.
   - If you connect a custom budget/threshold control to `POST /api/v1/scenarios/solve`, handle **HTTP 503** gracefully (show a notice that live solving needs the Stage 05b travel-time matrix) and fall back to the nearest precomputed plan.
   - Display site `suitability` as informational context only — never present it as an eligibility gate (`D-019`).
6. **Mandatory Data Attributions (`O-08`):** Call `GET /api/v1/methodology` and render `licensing_attributions` (OpenStreetMap ODbL, HCP RGPH 2024, Healthsites.io, HDX COD-AB, Copernicus GLO-30) in the dashboard footer or "About / Sources" modal.
7. **Pagination & Filtering:** `/api/v1/douars` supports `limit` up to `3500` (so you can load all 3,017 TTH douars in one call if needed) or filter by `province`, `commune_code`, `confidence`, and `has_r1`.

### For Soulaymane (ML & Team Lead)
1. **Handoff Schema Stability (`D-021`):** Keep column names in `output/handoff/` frozen at schema **`v1.6.0`** (`r1_villages.csv`, `r1_communes.csv`, `r2_plans.csv`, `r2_sites.csv`, plus `school_plans.csv`, `school_sites.csv`), or coordinate any bump before running `make db-reload`. The school files are loaded by `make db-load` and exposed at `/api/v1/school-scenarios`.
2. **Schema reload:** `v1.6.0` is the zero-fallback revision. It keeps 792
   `r1_villages` rows but 212 are `unlocated` with blank geometry/access/EARI/ABI
   fields; nullable integers are written as blanks. `r1_communes.csv` adds
   `douars_located`, `douars_unlocated`, `population_located` and
   `population_unlocated`. The health equity group is 29 douars / 9,697 people;
   the school equity group is 35 douars / 1,653 children. Run `make db-reload`
   after pulling the handoff.
3. **Regional M1 Separation:** `scripts/14_m1_regional_predict.py` writes to `output/tables/m1_predictions_tth.csv` and PostGIS table `r1_m1_tth` without modifying `r1_m1` or `r1_villages`.
4. **No Euclidean Fallback (`D-017`):** `POST /api/v1/scenarios/solve` strictly reads `chefchaouen_site_douar_times.parquet` (`site_id`, `douar_code`, `time_winter_min`) and calls `rifaccess.optimize.solve_mclp` directly.

### For Mohamed (Geo Lead)
1. **Syncing Updated Geo Layers:** Whenever `tth_communes.gpkg`, `facilities_tth.parquet`, or `douars_geolocated.parquet` are regenerated, run `make db-reload` and `make db-check` to refresh PostGIS.
2. **Unlocking Live Custom Optimization:** Sharing `data/interim/chefchaouen_site_douar_times.parquet` (and `candidate_sites_chefchaouen_scored.parquet`) enables `200 OK` responses on `POST /api/v1/scenarios/solve`.

