# RifAccess — Planner dashboard

Interactive dashboard that turns the R1 diagnosis and the R2 investment scenarios into a tool a
planner can use: where people are isolated, why, and where to invest.

**Pilot:** Chefchaouen province — 792 douars (580 located, 212 unlocated), 27 rural communes, 349,519 people.
**Owner:** Rim (product / frontend).
**Stack:** Next.js 16 (App Router) · React 19 · TypeScript · MapLibre GL 6.20.
**Contract:** handoff schema 1.6.0 (EARI, school EARI, nullable geometry, `unlocated` tier).

> The dashboard must work without its author. Everything it shows comes from versioned files or
> from the platform API — no notebook, no manual step.

---

## Quick start

Requires Node.js 20.9 or later. From the `dashboard/` folder:

```bash
npm install        # once
npm run dev        # http://localhost:5175
```

- `npm run dev` first copies the data into `public/data/` (`scripts/sync-data.mjs`):
  `../output/handoff` → `public/data/handoff`, `../output/tables` → `public/data/tables`,
  `./data` → `public/data/layers`. `public/data/` is generated, not committed.
- `npm run build` produces a static site in `out/` (no Node server needed); `npm start` serves it on port 5175.
- `npm run typecheck` runs the TypeScript compiler.
- An internet connection is needed for the basemap (Esri satellite imagery, AWS terrain tiles).
- The **Assistant** page consumes the standalone local RAG API at `http://localhost:8001/api/v1` (override with `NEXT_PUBLIC_ASSISTANT_API_URL`). The RAG backend is not embedded or modified.
- The **global copilot** is available on every page from the sidebar **Assistant IA** button (and a floating launcher on non-map pages, or `Ctrl/⌘ K`). It streams the same source-cited RAG answers with page-aware prompts, quick map actions and an **Explorer** progress panel stored locally (visited views + questions). It is hidden on `/assistant` to avoid duplicating the full workspace.
- The **map and scenario docks** also expose an **Assistant** tab. It shows the Notion-style orb, a changing status line, the current map/scenario context, starter prompts and the exploration score; a prompt opens the global panel and sends the question. The avatar uses a slow gradient orbit, a faster orbit while the model is thinking, and a single rotating status line (no cartoon mascot).
- Port 5175 is in the API CORS allow-list (`api/main.py`); the API itself runs on 8000.

Each sidebar item is a real route: `/` (dashboard), `/assistant` (RAG assistant), `/carte` (map), `/douars`, `/scenarios`, `/brief` and `/method`. The old single-page static version has been removed.

---

## Screens

| Screen | What it shows |
|---|---|
| **Dashboard** | Landing overview: province KPIs, seasonal exposure, service bundle, EARI mini-map, most affected communes, health and school access, investment snapshot and data confidence. |
| **Assistant** | Streaming chat with the local RAG service: source-cited answers, deterministic/LLM mode, follow-up suggestions, conversation persistence, service health and a “Voir sur la carte” action when the answer has a map focus. |
| **Global copilot** | A Notion-style assistant panel on every page: page-aware starter prompts, streaming answers, source chips, map actions, `Ctrl/⌘ K`, and a small **Explorer** mission tracker with a completion badge and confetti. |
| **Isolation map** | 580 located douars on a 3D satellite basemap, coloured by isolation score or travel time (health centre, hospital, primary school, road). 212 unlocated douars are kept in the inventory but not drawn. Douar and commune cards, search with location pin, confidence filter, season switch (summer / winter / heavy snow), access-time surface, commune boundaries and facilities. |
| **Map measure** | Direct distance plus a terrain-aware walking estimate: samples the Copernicus DEM along the line, applies Tobler slope speed, reports D+/D−, altitude range and profile, and multiplies by a season factor calibrated from the 580 walk legs (summer ×1.00, winter ×1.50, heavy snow ×1.89 in the current data). Clearly labelled off-road; switching the dashboard season updates the estimate. |
| **Itineraries (Trajet)** | The douar card draws the real walking + driving route to the nearest **hospital**, **health centre** or **official primary school**. Walking legs are dashed orange, the driving leg is solid blue, and map labels show each leg's time and the destination. An **ambulance** (hospital/health) or **school bus** (school) follows the route and stops at the destination. The route is rebuilt from the Stage 05 two-leg engine (anisotropic Tobler walk to the road, OSM road graph, Dijkstra), follows the selected season, and automatically frames the itinerary. |
| **Priority douars** | Full-width, map-free data workspace: KPI strip, search, commune/level/confidence filters, sortable table with EARI, summer/winter health times, school EARI, services, vulnerability and confidence; clicking a row unfolds the full douar profile (access times by season, priority indices, nearest school, reasons) with CSV export. |
| **Investment scenarios** | Health-centre and primary-school plans for each budget and threshold. The three objectives (efficient, balanced, equity-first) are shown side by side as a trade-off, with before/after figures and the selected sites on the map. Selected sites are clickable on the map (★) and in the Sites tab, opening a site sheet with plan, cost, coordinates, plan benefit, screening flags and raw constraint distances. Live solving when the API is available. |
| **Synthesis report** | Full-width decision report for the whole province or a single commune: six headline KPIs, EARI mini-map, priority communes, three health plans with coverage and site screening, school access, assumptions, limits and sources. Print/PDF keeps a compact A4 layout. |
| **Method & limits** | Full-width methodology reference with summary KPIs, a sticky section index, distance-vs-access gap, EARI construction, calculation chain, M1 quality by confidence tier, SHAP drivers, threshold/season/scenario sensitivity, rank stability, equity, team maps, assumptions, caveats, licences and print/PDF. |

### Display rules (from `output/handoff/README.md`)

- Geolocation confidence is always visible. Unlocated douars have no coordinates and are excluded from the map and access indicators; they are counted in the UI and the method page, never placed at `(0, 0)`.
- M1 is shown as an 80% range, never as a precise value. Headline times are the Stage 05 GIS times.
- The three R2 plans are a trade-off, not a ranking. Site `suitability` is never shown.
- Costs and thresholds are presented as scenario assumptions. "Desk-validated, not field-validated" is stated on every screen.

---

## Data sources

### Contract (versioned)

| Source | Used for |
|---|---|
| `output/handoff/r1_villages.csv` | Douars, isolation score, travel times, reasons, M1 interval, rank |
| `output/handoff/r1_communes.csv` | Commune cards, priority rank, coverage |
| `output/handoff/r2_plans.csv`, `r2_sites.csv` | Health-centre scenarios |
| `output/handoff/school_plans.csv`, `school_sites.csv` | Primary-school scenarios |
| `output/handoff/manifest.json` | Schema version (1.x expected), headline numbers |
| `output/tables/desk_*.csv`, `m1_cv_metrics.csv`, `m1_feature_importance.csv`, `feature_dictionary.csv` | Method & limits page |

### Derived assets in `dashboard/data/`

Built from Stage 05 working files in `data/interim/` (not versioned upstream). Values are kept
**only where they match the contract**; elsewhere the dashboard shows "not computed".

| File | Source | Consistency check |
|---|---|---|
| `communes.geojson` | `data/interim/osm/tth_communes.geojson` (Chefchaouen, simplified to 1e-4°) | 27/27 pilot communes matched |
| `facilities.geojson` | `data/interim/facilities_tth.geojson` (pilot bbox + 0.15°) | 452 facilities |
| `access_health_winter.png`, `access_health_summer.png`, `access_health.json` | `data/interim/rasters/chefchaouen_access_health_{winter_moderate,summer}.tif` (UTM 30N, 90 m), reprojected and clipped to the province | Raster vs. contract at located douar locations |
| `season_times.csv` | `douars_access_chefchaouen.parquet` — summer and severe-winter times per service | 580 located douars |
| `health_legs.csv` | `douars_access_chefchaouen.parquet` — walk and drive legs to the health centre | 580 located douars; legs sum to the total |
| `routes-hospital.json`, `routes-health.json`, `routes-school.json` | Stage 05 two-leg engine — drawable `w1` walk / `d` drive / `w2` walk geometries with summer, winter and severe-snow times, one file per destination | 580 located douars × 3 destinations; health and school geometries match the historical routes, hospital totals match the contract (max |diff| < 0.01 min). Hospital geometry is simplified to ~30 m for map display; times are unchanged. |
| `severe_summary.json` | Same file — population beyond 60 min per season | 8,525 summer / 38,534 winter / 67,129 severe; located population 263,831 |

If Stage 05 is regenerated, these files must be rebuilt. The long-term fix is to add the summer,
severe-winter and walk/drive columns to the handoff contract (minor schema bump).

---

## Backend integration

The dashboard uses the platform API (`api/`, see `docs/platform-handoff.md`) when it answers, and
falls back to the files above otherwise. A badge in the sidebar shows the active source.

- Detection: `GET http://localhost:8000/api/v1/health` (1.5 s timeout). Set in `src/lib/config.ts > api`.
- `GET /douars?limit=3500` — pilot douars plus 2,225 douars from the other TTH provinces. Outside the pilot, only the regional M1 surrogate exists; it is labelled as model-predicted with its 80% interval ("Region TTH" scope switch).
- `GET /communes`, `/facilities`, `/methodology` (weights, thresholds, licence attributions).
- `GET /scenarios`, `/scenarios/{plan_id}` — health plans. School plans are read from the handoff (not loaded in PostGIS yet).
- `POST /scenarios/solve` — "Live solve" form in the scenarios screen. HTTP 503 (missing Stage 05b matrix) is reported to the user and the precomputed plans stay on screen.
- IDs are handled as strings (D-002), coordinates are EPSG:4326 (D-005).

---

### EARI and equity (contract 1.6.0, decision D-026)

- **EARI** is the priority/display index: default map indicator, card gauge (with rank, top-20 % flag
  and the old score as reference), priority-list rank and column, brief tables. The old isolation score
  stays available as "Ancien score d'isolement (référence)". Display levels (Très isolé…Accessible) are
  unchanged (old rule, to validate).
- **Service bundle** (`service_bundle`, 0–5) is shown in the card; **double disadvantage**
  (`equity_intersection`, vulnerability ∩ EARI, 29 douars / 9,697 people) as a badge, a list filter,
  commune counts and the brief. In health scenarios the "vulnérables" figures now refer to this group.
- Method page section "1 bis" reads `output/tables/index_spike_summary.json` and `index_equity_groups.csv`.

### Stage 05c additions (Mohamed, `data/interim/`)

| File in `dashboard/data/` | Source | Used for |
|---|---|---|
| `site_constraints.csv` | `candidate_sites_constraints_chefchaouen.csv` (511 sites) | Flags on proposed sites: protected area, forest (OSM), river distance (OSM), JRC flood zones 100/500 yr. Screening signals, not exclusions. |
| `facilities.geojson` (updated) | `health_facility_capacity_chefchaouen.csv`, `health_capacity_category_mapping.csv`, `primary_schools_official_chefchaouen.csv` | Official MSPS category of the 73 health facilities in tooltips; the 151 official primary schools (142 located) replace the OSM primary schools of Chefchaouen. |

| `constraints_protected_areas.geojson`, `constraints_forest.geojson`, `constraints_rivers.geojson` | `chefchaouen_constraints.gpkg` (OSM, EPSG:4326), simplified | Map legend switches (off by default): Talassemtane national park, forests, rivers. |
| `flood_zones.png` + `flood_zones.json` | `data/raw/flood/ID108_N40_W10_RP100/RP500_depth.tif` (JRC) cropped to the pilot | Map legend switch: dark blue = 100-year flood, light blue = 500-year only. |

Conversion scripts (no GDAL needed) are kept with the derived files' history; the layers are signals to check on
the ground, not exclusions.

Other team outputs used: `output/maps/*.png` (copied to `public/data/maps/` by `sync-data`, shown as a gallery on the
Method page), `output/tables/index_top20_changes.csv` (douars entering/leaving the EARI top 20 %),
`output/tables/r2_sensitivity_summary.csv` (scenario sensitivity table), and `abi_per_capita` / `abi_total`
(access burden, person-hours per year — a team assumption) in the douar card.

The API's `/school-scenarios` is used for school plans when the API is up; high-confidence demand runs
(`demand_confidence = high`) are treated as a sensitivity and hidden.

---

## Configuration (`src/lib/config.ts`)

| Key | Purpose |
|---|---|
| `dataBase`, `layersBase`, `tablesBase` | Paths to the handoff, derived layers and tables (under `public/data/`) |
| `api` | API base URL, timeout, on/off |
| `thresholdMin` | Policy threshold (60 min) |
| `levels` | Display levels (very isolated / isolated / to watch / accessible) — **product choice, to validate** |
| `indicators` | Map indicators, fields per season, colour stops |
| `scenarios`, `objectives` | Budgets, thresholds and field names for health and school plans |
| `method` | Isolation weights and thresholds (copied from `config/parameters.yml`, overridden by `/methodology` when the API is up) |
| `layers`, `facilityTypes` | Default visible layers, facility icons |

---

## Code structure

```
dashboard/
├── package.json, next.config.mjs, tsconfig.json
├── scripts/sync-data.mjs     copies output/ and data/ into public/data/
├── data/                     derived layers (see above)
└── src/
    ├── app/                  layout.tsx, page.tsx, carte/, douars/, scenarios/, brief/, method/, assistant/
    ├── lib/
    │   ├── config.ts         product settings (no data)
    │   ├── types.ts          shapes of the handoff contract
    │   ├── data.ts           API client + file fallback, scenarios, live solve, method tables
    │   ├── store.ts          UI state (useSyncExternalStore) and actions
    │   ├── csv.ts, format.ts, texts.ts, facilityIcon.ts
    └── components/
        ├── Dashboard.tsx     loads data, renders the current route page
        ├── OverviewView.tsx  dashboard landing page
        ├── AssistantView.tsx RAG chat page (consumes the service on port 8001)
        ├── MapView.tsx       MapLibre map (layers, tooltip, pin, scenario sites, camera)
        ├── Sidebar.tsx, TopBar.tsx, SearchBox.tsx, Legend.tsx, DistPanel.tsx, Card.tsx
        └── ListView.tsx, ScenariosView.tsx, BriefView.tsx, MethodView.tsx, MiniMap.tsx, Services.tsx, Markdown.tsx
```

The map mounts on the map and scenario routes; the priority-douars page is a dedicated full-width table and the assistant is a source-cited chat workspace. Components change the shared state in `store.ts`, and small effects in
`MapView.tsx` push that state into MapLibre (filters, colours, selection, camera moves).

---

## Known limitations

- The isolation score exists for winter only; the season switch changes travel times, not the score.
- No access surface for severe winter (only summer and winter rasters exist).
- Some douars lack summer / severe-winter values for health, school or college (version differences in the working files).
- The map needs internet access; prepare screenshots or a recording as an offline fallback for demos.
- R3 (mobile convoy) is not implemented — optional, outside the critical path.
- 212 Chefchaouen douars (85,688 people) and 1,078 region-wide douars have no coordinates. They are excluded from the map and access indicators and reported separately; they are never imputed.

## Open questions

- Validate the display levels in `src/lib/config.ts > levels` (thresholds 50 / 15 on the isolation score).
- Add summer, severe-winter and walk/drive columns to `output/handoff/` so every douar is covered.
- Export the road network (`chefchaouen_road_edges.parquet`) as GeoJSON to show roads and tracks on the map.
