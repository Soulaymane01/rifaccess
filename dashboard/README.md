# RifAccess — Planner dashboard

Interactive dashboard that turns the R1 diagnosis and the R2 investment scenarios into a tool a
planner can use: where people are isolated, why, and where to invest.

> **To run and demo the project:** [../RUN_GUIDE.md](../RUN_GUIDE.md).
> **Official numbers (TTH vs pilot):** [../docs/canonical-numbers.md](../docs/canonical-numbers.md).
> This README covers the dashboard only; the project-wide overview is [../README.md](../README.md).

**Region:** Tanger-Tétouan-Al Hoceima (TTH) — 3,017 douars (1,939 located, 1,078 unlocated), 129 rural communes, 1,382,463 people.
**Pilot:** Chefchaouen — 792 douars (580 located, 212 unlocated), 27 rural communes; detailed route geometries and the historical raster access layer.
**Owner:** Rim (product / frontend).
**Stack:** Next.js 16 (App Router) · React 19 · TypeScript · MapLibre GL 6.20.
**Contract:** handoff schema 1.6.0 (EARI, school EARI, nullable geometry, `unlocated` tier).
**Last updated:** 2026-12-08.

> The dashboard must work without its author. Everything it shows comes from versioned files or
> from the platform API — no notebook, no manual step.

---

## Quick start

Requires Node.js 20.9 or later. From the `dashboard/` folder:

```bash
npm ci             # once
npm run dev        # http://localhost:5175
```

- `npm run dev` first copies the data into `public/data/` (`scripts/sync-data.mjs`):
  `../output/handoff` → `public/data/handoff`, `../output/tables` → `public/data/tables`,
  `./data` → `public/data/layers`. `public/data/` is generated, not committed.
- `npm run build` produces a static site in `out/` (no Node server needed); `npm start` serves it on port 5175.
- `npm run typecheck` runs the TypeScript compiler.
- An internet connection is needed for the basemap (Esri satellite imagery, AWS terrain tiles).
- The **Assistant** page consumes the standalone local RAG API at `http://localhost:8001/api/v1` (override with `NEXT_PUBLIC_ASSISTANT_API_URL`). The RAG backend is not embedded or modified.
- The **global copilot** is available from the floating launcher (`Ctrl/⌘ K`) and from the **Assistant** tab of the map/scenario docks. It streams the same source-cited RAG answers with page-aware prompts, quick map actions and an **Explorer** progress panel stored locally (visited views + questions). It is hidden on `/assistant` to avoid duplicating the full workspace.
- The **map and scenario docks** also expose an **Assistant** tab. It shows the Notion-style orb, a changing status line, the current map/scenario context, starter prompts and the exploration score; a prompt opens the global panel and sends the question. The avatar uses a slow gradient orbit, a faster orbit while the model is thinking, and a single rotating status line (no cartoon mascot).
- Port 5175 is in the API CORS allow-list (`api/main.py`); the API itself runs on 8000.

Each sidebar item is a real route: `/` (dashboard), `/assistant` (RAG assistant), `/carte` (map), `/douars`, `/scenarios`, `/brief` and `/method`. The old single-page static version has been removed.

### Mobile layout

Below **700 px** (and on phone landscape up to 950 × 520), the interface switches to a phone-first layout:

- the sidebar becomes a **bottom navigation bar** with icons and short labels;
- the map/scenario dock becomes a **bottom sheet above that bar**, with labelled tabs;
- the map top bar keeps a compact region chip, full-width search and season selector;
- dashboard, priority list, brief, method and assistant pages use the full width and stop above the bottom bar;
- the floating assistant button is hidden because the bottom bar already exposes the Assistant page;
- the scenario map fits the selected province without the desktop-side padding;
- tables remain horizontally scrollable inside their cards.

Tested at 390 × 844, 360 × 800 and 844 × 390.

### PWA / installation

The production build is installable as a PWA (manifest, maskable icons, service worker). The service worker is **never registered in `npm run dev`**: `PwaRegister` only registers it when `NODE_ENV === "production"`, so Next.js dev/HMR is unaffected.

```bash
npm run build   # next build + postbuild injects the page chunks into out/sw.js
npm start       # serves out/ on http://localhost:5175
```

- **Android / Chrome / Edge**: use the in-app **Installer** banner, or the browser menu → “Installer l’application”. The banner can be dismissed and is hidden for 14 days.
- **iPhone / iPad Safari**: Share → “Sur l’écran d’accueil”. iOS has no `beforeinstallprompt`, so the app shows a short Share hint instead.
- **Secure context required**: `http://localhost` is accepted for desktop testing, but a phone opening `http://192.168.x.x:5175` will not be offered installation. Serve the frontend over HTTPS (reverse proxy, tunnel or deployment) to install it on a phone.
- **Offline**: the app shell, all routes, the scenario CSVs, the Method tables, the access rasters and the core TTH layers are precached (≈10 MB on first install); pages and data use network-first with a cached fallback. The satellite/terrain basemap is external and cannot be guaranteed offline. `public/data/maps/` (577 MB) is deliberately never cached by the service worker, and the large Method gallery images (5–6 MB each) are loaded on demand. Visited access rasters can still be kept by the browser’s HTTP cache.
- **Updates**: `scripts/build-sw.mjs` runs as `npm postbuild` and injects the build id and hashed chunks. A new deployment installs a new service worker and keeps the previous cache generation while old tabs are open. If a device seems stuck on an old version, close/reopen the app or clear site data.

PWA files: `public/manifest.json`, `public/sw.js`, `public/offline.html`, `public/icons/`, `src/components/PwaRegister.tsx` and `scripts/build-sw.mjs`. Nginx already serves `manifest.json` as `application/json`, so no Docker MIME change is needed.

---

## Screens

| Screen | What it shows |
|---|---|
| **Dashboard** | Landing overview for the 8 TTH provinces: douar/population KPIs, seasonal exposure, service bundle, EARI mini-map, most affected communes, health and school access, investment snapshot and data confidence. |
| **Assistant** | Streaming chat with the local RAG service: source-cited answers, deterministic/LLM mode, follow-up suggestions, conversation persistence, service health and a “Voir sur la carte” action when the answer has a map focus. |
| **Global copilot** | A Notion-style assistant panel on every page: page-aware starter prompts, streaming answers, source chips, map actions, `Ctrl/⌘ K`, and a small **Explorer** mission tracker with a completion badge and confetti. |
| **Isolation map** | 1,939 located douars across the 8 TTH provinces on a 3D satellite basemap, coloured by isolation score or travel time (health centre, hospital, primary school, road). 1,078 unlocated douars are kept in the inventory but not drawn. Douar and commune cards, search with location pin, confidence filter, season switch (summer / winter / heavy snow), TTH access-time raster, commune boundaries and facilities. |
| **Map measure** | Direct distance plus a terrain-aware walking estimate: samples the Copernicus DEM along the line, applies Tobler slope speed, reports D+/D−, altitude range and profile, and multiplies by a season factor calibrated from the TTH walk legs (summer ×1.00, winter ≈×1.50, heavy snow from the TTH service ratios). Clearly labelled off-road; switching the dashboard season updates the estimate. |
| **Itineraries (Trajet)** | The douar card draws the real walking + driving route to the nearest **hospital**, **health centre** or **official primary school** for the 8 TTH provinces. Walking legs are dashed orange, the driving leg is solid blue, and map labels show each leg's time and the destination. An **ambulance** (hospital/health) or **school bus** (school) follows the route and stops at the destination. Route data is one file per province and destination; times match the access tables (max difference < 1.1 min in the generation gate). |
| **Priority douars** | Full-width, map-free data workspace for all TTH douars: KPI strip, search, province/commune/level/confidence filters, sortable table with regional rank, EARI, summer/winter health times, school EARI, services, vulnerability and confidence; clicking a row unfolds the full douar profile with CSV export. |
| **Investment scenarios** | Health-centre and primary-school plans for each TTH province, budget and threshold. The province selector scopes the **27 precomputed plans per province** (216 health + 216 school TTH-wide); the three objectives (efficient, balanced, equity-first) are shown as a trade-off, with before/after figures and the selected sites on the map. Selected sites are clickable on the map (★) and in the Sites tab, opening a site sheet with plan, cost, coordinates, plan benefit, screening flags and raw constraint distances. Live solving when the API is available. |
| **Synthesis report** | Full-width decision report for the whole TTH region, one province or one commune: six headline KPIs, EARI mini-map, priority communes, three health plans with coverage and site screening (province scope), school access, assumptions, limits and sources. Print/PDF keeps a compact A4 layout. |
| **Method & limits** | Full-width methodology reference with a TTH coverage table by province, summary KPIs, a sticky section index, distance-vs-access gap, EARI construction, calculation chain, pooled TTH M1 metrics, pilot validation detail by confidence tier, SHAP drivers, threshold/season/scenario sensitivity, rank stability, equity, team maps, assumptions, caveats, licences and print/PDF. |

### Display rules (from `output/handoff/README.md`)

- Geolocation confidence is always visible. Unlocated douars have no coordinates and are excluded from the map and access indicators; they are counted in the UI and the method page, never placed at `(0, 0)`.
- M1 is shown as an 80% range, never as a precise value. Headline times are the Stage 05 GIS times.
- The three R2 plans are a trade-off, not a ranking. Site `suitability` is never shown.
- Costs and thresholds are presented as scenario assumptions. "Desk-validated, not field-validated" is stated on every screen.

---

## Data sources

### Contract (versioned, one package per province)

| Source | Used for |
|---|---|
| `output/handoff/[<slug>/]r1_villages.csv` | Douars, isolation score, travel times, reasons, M1 interval, ranks (8 packages) |
| `output/handoff/[<slug>/]r1_communes.csv` | Commune cards, province/regional priority ranks, coverage |
| `output/handoff/[<slug>/]r2_plans.csv`, `r2_sites.csv` | Health-centre scenarios (27 per province) |
| `output/handoff/[<slug>/]school_plans.csv`, `school_sites.csv` | Primary-school scenarios (27 per province) |
| `output/handoff/[<slug>/]manifest.json` | Schema version (1.x expected), province headline numbers |
| `output/tables/desk_*.csv`, `m1_cv_metrics*.csv`, `m1_feature_importance.csv`, `feature_dictionary.csv` | Method & limits page |

The dashboard reads the platform API first; when it is unavailable, it falls back to the
consolidated TTH files in `dashboard/data/tth/` generated from the eight province packages.

### Derived assets in `dashboard/data/`

Built from the province handoff packages and Stage 05 working files. Values are kept
**only where they match the contract**; elsewhere the dashboard shows "not computed".

| File | Source | Consistency check |
|---|---|---|
| `communes.geojson` | `data/interim/osm/tth_communes.gpkg` (146 TTH polygons, simplified) | 129 rural communes in R1; 17 urban polygons kept as context, not analysed |
| `facilities.geojson` | `data/interim/facilities_tth.parquet` (all located facilities) | 1,282 located facilities across the 8 provinces |
| `access_health_winter.png`, `access_health_summer.png`, `access_health.json` | mosaic of the 8 `data/interim/rasters/<province>_access_health_{winter_moderate,summer}.tif` (EPSG:32630, 90 m) | TTH-wide access surface, same 0/15/30/60/120/240 min palette |
| `season_times.csv` | `douars_access_<province>.parquet` — summer and severe-winter times per service | 3,017 TTH douars, 8 provinces |
| `health_legs.csv` | `douars_access_<province>.parquet` — walk and drive legs to the health centre | 3,017 TTH douars; legs sum to the total |
| `severe_summary.json` | Same files — population beyond 60 min per season | 924,160 located people; 34,400 summer / 101,810 winter / 165,201 severe |
| `site_constraints.csv` | `candidate_sites_constraints_<province>.csv` | 3,906 candidate sites across 8 provinces |
| `tth/r1_villages.csv`, `tth/r1_communes.csv` | Concatenation of the 8 province handoffs, with regional ranks | 3,017 douars, 129 rural communes |
| `tth/r2_plans.csv`, `tth/r2_sites.csv`, `tth/school_plans.csv`, `tth/school_sites.csv` | Concatenation of the 8 province scenario packages | 216 health plans, 189 health sites, 216 school plans, 376 school sites |
| `tth/manifest.json` | Aggregated TTH headline (coverage, EARI, pooled M1, 8M/60 health and 4M/30 school snapshots) | 8 provinces, 3,017 douars |
| `routes/<province>/<kind>.json` | Stage 05 two-leg engine — drawable `w1` walk / `d` drive / `w2` walk geometries, one file per province and destination | 24 files, 1,939 located douars × 3 destinations; generation gate matches the access tables (max < 1.1 min) |
| `constraints_protected_areas.geojson`, `constraints_forest.geojson`, `constraints_rivers.geojson`, `flood_zones.png/json` | `data/interim/chefchaouen_constraints.gpkg`, JRC flood crop | Chefchaouen pilot map overlays (off by default) |

Rebuild the TTH layers from the repository root with:

```bash
.venv/bin/python scripts/build_tth_frontend_layers.py   # handoff, communes, facilities, seasonal tables, constraints
.venv/bin/python scripts/build_tth_routes.py            # 24 route files, one per province and destination
.venv/bin/python scripts/build_tth_access_rasters.py    # TTH access mosaic (summer / winter)
```

The long-term fix is still to add the summer, severe-winter and walk/drive columns to the handoff
contract (minor schema bump); the current derived files follow the existing 1.6.0 columns.

---

## Backend integration

The dashboard uses the platform API (`api/`, see `docs/platform-handoff.md`) when it answers, and
falls back to the files above otherwise. A badge in the sidebar shows the active source.

- Detection: `GET http://localhost:8000/api/v1/health` (1.5 s timeout). Set in `src/lib/config.ts > api`.
- `GET /douars?limit=3500` — all 3,017 TTH douars (1,939 located with Stage 05 GIS times, 1,078 unlocated with blank access fields). No synthetic coordinates are returned.
- `GET /communes` — 146 TTH communes; 129 rural communes carry R1 indicators, the 17 urban polygons are context only.
- `GET /facilities`, `/methodology` (weights, thresholds, licence attributions).
- `GET /scenarios`, `/scenarios/{plan_id}` and `/school-scenarios`, `/school-scenarios/{plan_id}` — 216 health plans and 216 school plans across the 8 provinces. The province query scopes the 27 plans used by the screen.
- `POST /scenarios/solve` — "Live solve" form in the scenarios screen, with a `province` parameter. HTTP 503 (missing site→douar matrix for that province) is reported to the user and the precomputed plans stay on screen.
- IDs are handled as strings (D-002), coordinates are EPSG:4326 (D-005).

---

### EARI and equity (contract 1.6.0, decision D-026)

- **EARI** is the priority/display index: default map indicator, card gauge (with rank, top-20 % flag
  and the old score as reference), priority-list rank and column, brief tables. The old isolation score
  stays available as "Ancien score d'isolement (référence)". Display levels (Très isolé…Accessible) are
  unchanged (old rule, to validate).
- **Service bundle** (`service_bundle`, 0–5) is shown in the card; **double disadvantage**
  (`equity_intersection`, vulnerability ∩ EARI, 104 douars / 34,356 people in the TTH manifest) as a badge,
  a list filter, commune counts and the brief. In health scenarios the "vulnérables" figures now refer to this group.
- The TTH manifest aggregates EARI and school EARI; the detailed `index_spike_summary.json` / `index_equity_groups.csv`
  tables remain the Chefchaouen pilot validation.

### Stage 05c additions (Mohamed, `data/interim/`)

| File in `dashboard/data/` | Source | Used for |
|---|---|---|
| `site_constraints.csv` | `data/interim/candidate_sites_constraints_<province>.csv` (8 provinces) | Flags on 3,906 proposed sites: protected area, forest (OSM), river distance (OSM), JRC flood zones 100/500 yr. Screening signals, not exclusions. |
| `facilities.geojson` (updated) | `data/interim/facilities_tth.parquet` | 1,282 located facilities across TTH; official MSPS categories and official primary schools in tooltips. |

| `constraints_protected_areas.geojson`, `constraints_forest.geojson`, `constraints_rivers.geojson` | `chefchaouen_constraints.gpkg` (OSM, EPSG:4326), simplified | Chefchaouen pilot map overlays (off by default): Talassemtane national park, forests, rivers. |
| `flood_zones.png` + `flood_zones.json` | `data/raw/flood/ID108_N40_W10_RP100/RP500_depth.tif` (JRC) cropped to the pilot | Chefchaouen pilot map overlay: dark blue = 100-year flood, light blue = 500-year only. |

Conversion scripts (no GDAL needed) are kept with the derived files' history; the layers are signals to check on
the ground, not exclusions.

The TTH consolidation is reproducible with `scripts/build_tth_frontend_layers.py` (run from the repository root);
it reads the eight `output/handoff/<slug>/` packages and the `data/interim/douars_access_<slug>.parquet` files.

Other team outputs used: `output/maps/*.png` (copied to `public/data/maps/` by `sync-data`, shown as a gallery on the
Method page; Chefchaouen pilot maps), `output/tables/index_top20_changes.csv` (douars entering/leaving the EARI top 20 %),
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
└── data/tth/                 consolidated 8-province handoff (3,017 douars, 216 plans)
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
- The access surface exists for summer and moderate winter only; the severe-snow toggle shows the moderate-winter surface, labelled as such.
- Some douars lack summer / severe-winter values for health, school or college (version differences in the working files).
- The map needs internet access; prepare screenshots or a recording as an offline fallback for demos.
- The PWA caches the app shell, routes, scenario CSVs, Method tables and access rasters (≈10 MB), but **not** the external basemap/terrain tiles nor the large Method gallery images (5–6 MB each). Offline, the local vector layers and data remain usable.
- The Docker full stack needs a one-time PostGIS load for API data and live solving; if the API is running with an empty database, load the data before the demo (or stop the API to force the files fallback).
- R3 (mobile convoy) is not implemented — optional, outside the critical path.
- The protected-area, forest, river and flood polygon overlays remain Chefchaouen pilot layers; the candidate-site flags used by scenarios are TTH-wide.
- 1,078 TTH douars (458,303 people; including the 212 Chefchaouen douars) have no coordinates. They are excluded from the map and access indicators and reported separately; they are never imputed.

## Open questions

- Validate the display levels in `src/lib/config.ts > levels` (thresholds 50 / 15 on the isolation score).
- Add summer, severe-winter and walk/drive columns to `output/handoff/` so every douar is covered.
- Export the road network (`chefchaouen_road_edges.parquet`) as GeoJSON to show roads and tracks on the map.
