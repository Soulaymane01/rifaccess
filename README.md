# RifAccess / SihaMap — Datathon Data-Territoires 2026

**Region:** Tanger-Tétouan-Al Hoceima (TTH / TTA), Morocco
**Question:** Where should we build or send a service so that the most isolated villages get access first?

**Core flow:** Data → GIS → M1/R1 → M2 + OR/R2 → planner. The mobile convoy (R3) is an optional add-on.

---

## Repository map

```
.
├── config/
│   ├── parameters.yml      # thresholds, weights, CRS, seasons
│   └── sources.json        # every data source, URL, licence, status
├── data/
│   ├── raw/                # immutable downloads (git-ignored, manifest committed)
│   ├── interim/            # cleaned and joined layers (git-ignored)
│   ├── processed/          # analysis-ready outputs (git-ignored)
│   └── external/           # third-party extracts (git-ignored)
├── docs/
│   ├── data.md             # inventory, links, first findings
│   ├── team.md             # 4 roles, RACI, weekly focus
│   ├── decisions.md        # accepted and open decisions
│   ├── architecture/       # method + history
│   ├── guides/             # plain-language guide
│   ├── plan/               # four-week plan
│   └── visuals/            # four visuals + A3 pack
├── pipelines/              # 10 stages: boundaries → geolocate → access → features → M1 → M2 → validate
├── src/rifaccess/          # shared Python package (config, geo helpers)
├── scripts/
│   ├── download_data.py    # manifest-driven downloader
│   ├── check_data.py       # verifies the core set
│   └── prepare_hcp.py      # douar table + verification maps
├── tests/                  # smoke tests
├── notebooks/              # engineering evidence + exploration
├── output/
│   ├── maps/               # verification maps
│   ├── tables/             # province summary, later R1/R2 tables
│   └── reports/            # one-page briefs
├── models/                 # model artifacts + cards (git-ignored)
├── Makefile
├── pyproject.toml
└── requirements.txt
```

---

## Quick start

```bash
# 1. Data — works with the system Python
make data          # download 26 core files (~490 MB)
make data-check    # verify 26/26

# 2. Geo environment — Python 3.11 (the system 3.14 is too new for the geo stack)
~/.pyenv/versions/3.11.9/bin/python -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. First clean tables and maps
.venv/bin/python scripts/prepare_hcp.py

# 4. Tests
.venv/bin/pytest -q
```

### Quick start — Docker, PostGIS & FastAPI

```bash
# 1. Start PostGIS (port 5433) and FastAPI (port 8000)
docker compose up -d

# 2. (Optional) Re-run regional M1 inference across all 3,017 TTH douars
make m1-regional

# 3. Load master TTH layers, regional M1 predictions, and ML handoff into PostGIS
make db-load        # or: make db-reload
make db-check       # verify table row counts

# 4. Run full test suite (API + PostGIS + optimizer + smoke tests)
.venv/bin/pytest -v
```

- **Planner dashboard:** `make dashboard` → `http://localhost:5175/dashboard/` (handoff fallback works without the API)
- **RAG backend:** `make rag-api` → `http://localhost:8001/docs` (JSON + SSE streaming, local Ollama, read-only PostGIS; see `docs/rag-backend.md`)
- **Interactive API docs (Swagger UI):** `http://localhost:8000/docs`
- **Health check:** `http://localhost:8000/api/v1/health`
- **Platform handoff guide:** see [`docs/platform-handoff.md`](docs/platform-handoff.md)

---

## What is already done

| Item | Status |
|---|---|
| Core data | **28/28 files, 504.6 MB**, manifest with SHA-256 |
| HCP douars | **3,017** douars, 8 provinces, 129 rural communes, 591 fractions |
| HCP distances | 6 columns: paved road, carrossable road, primary, collège, lycée, health centre/hospital |
| Communes | **146 polygons** from OSM `admin_level=8`, saved as GeoPackage |
| Facilities | 883 health + 1,625 education points (HOT/OSM); 888 Healthsites points |
| Terrain | 8 Copernicus DEM tiles, 30 m |
| Population grid | WorldPop 2024, 100 m |
| Maps | `output/maps/tth_communes.png`, `output/maps/tth_facilities.png` |
| Tables | `output/tables/hcp_douars_by_province.csv` |
| Geoinfo bundle | Verified 37/37; 146 communes, 3,017 douars, 792 access rows (580 located), metrics match |
| M1 baseline | Ridge surrogate: spatial CV MAE **13.9 min**, R² **0.58**, conformal 80% interval |
| Desk validation | Confidence-aware R1: high-confidence gap **22.7 pp** vs **26.1 pp** all located; top-20 stable **18/20**; 212 unlocated reported separately |
| M2 candidate sites + suitability | 511 feasible; **474 eligible** after protected-area/100-yr-flood exclusions; 33 located health centres; AUC **0.934** / AP **0.650** |
| R2 scenarios | 27 plans; 8M/60 efficient/balanced: **+3.49 pp**, 9,198 people, equity group **+928**; equity-first **+1.88 pp / 1,462 equity**; 60 min is the binding threshold; all-located demand primary; equity group = vulnerability ∩ EARI; protected/flood-100 excluded |
| Isolation index | **EARI** adopted as the R1 priority/display index; old R1 score kept as reference; R2 health equity group = **vulnerability ∩ EARI** (29 douars / 9,697 people) |
| Sensitivity | Direction robust to ±15 min, ±20% budget/cost and demand weights; exact sites are scenario-dependent |
| School siting | Official **151 schools** (142 located); HCP **7–12** demand in 580 located douars; **62.6%** within 30 min, **13,383** beyond; 4M/30 efficient **+3.04 pp / 1,088 children** vs equity-first **298 equity children**; school EARI group = 35 douars / 1,653 children |
| Capacity diagnostic | No beds/staff/classrooms; relative health pressure table + selected-site pressure (`docs/capacity.md`) |
| Engineering evidence | Model-family comparisons, MCLP vs greedy/p-median/M2 ranking, executed notebooks (`docs/engineering-evidence.md`) |
| Handoff package | Stable CSV/JSON contract for the dashboard/API in `output/handoff/` (schema v1.6.0, health + school, primary-age demand, EARI/equity/constraints, explicit unlocated counts) |
| Platform API | PostGIS + FastAPI, TTH-wide douars/communes, **216 health + 216 school plans** (27 per province), pooled TTH M1; Docker stack documented in `docs/platform-handoff.md` |
| Final report draft | `docs/final-report.md`: findings, trade-off, limits and 10-minute pitch outline |
| System report | `docs/system-report.md`: data flow, both ML models, decision layer, validation and improvement roadmap |
| TTH ML Phase B + C | 8 provinces, **3,906 candidate sites**, pooled TTH M1, per-province R1/M2/R2/schools/EARI/capacity and **8 handoff packages** (Chefchaouen at the root, 7 in `output/handoff/<slug>/`). Al Hoceima HCP attributes were repaired for 355/429 located douars; the remaining 74 keep genuine NaN. See [`docs/tth-ml-scaleup.md`](docs/tth-ml-scaleup.md) |

The two data facts that matter most:

1. **The HCP douar file has distances but no coordinates.** The distances are a ready-made validation layer.
2. **The OSM/HOT facility points are urban-biased.** Official lists + geocoding + confidence are required.

See **`docs/data.md`** for the full inventory, direct links and findings.

---

## Visuals

| File | What it is |
|---|---|
| `docs/visuals/rifaccess-village-story.png` | Non-technical one-village story |
| `docs/visuals/rifaccess-technical-map.png` | Technical architecture with the tools |
| `docs/visuals/rifaccess-geo-toolkit.png` | Geo concepts, tools and learning order |
| `docs/visuals/rifaccess-plan.png` | Four-week visual plan |
| `docs/visuals/rifaccess-visual-pack.pdf` | All four on A3 pages |
| `docs/guides/rifaccess-simple-guide.pdf` | 7-page plain-language guide |
| `docs/architecture/rifaccess-system-architecture.md` | Detailed method and architecture |

The superseded originals are archived outside the repository at `/home/soulaymane/dev/Hackathons/datathon-docs` and are not tracked by git. See `docs/architecture/history.md`.

---

## Team

Four roles:

| Name | Role | Owns |
|---|---|---|
| **Soulaymane** | **ML + Team Lead** | Feature store, M1/R1, M2, MCLP/p-median, validation |
| **Mohamed** | **Geo** | Data, CRS, douar geolocation, cost surface, access engine |
| **Taha** | **Platform** | Pipeline, PostGIS, API, deployment, reproducibility |
| **Rim** | **Product** | Dashboard, MapLibre, UX, narrative, pitch |

See **`docs/team.md`** for the RACI, the weekly focus and the first 48 hours.

---

## Plan

The four-week plan:

1. **Week 1 — Data:** CRS, commune crosswalk, douar geolocation, pilot province.
2. **Week 2 — R1:** cost surface, walk + drive, E2SFCA, M1, first map.
3. **Week 3 — R2:** candidate sites, M2, MCLP/p-median, dashboard.
4. **Week 4 — Proof:** desk validation, sensitivity, report, pitch.

See **`docs/plan/rifaccess-plan.md`** and **`docs/visuals/rifaccess-plan.png`**. The convoy is outside the critical path.

---

## Data

- Machine-readable sources: `config/sources.json`
- Download log: `data/raw/MANIFEST.csv`
- Inventory and findings: `docs/data.md`
- Download: `make data` or `python3 scripts/download_data.py --tier core`
- Check: `make data-check`

---

## Status

**Data foundation:** done. **Access engine:** all 8 TTH provinces done (3,017 douars, 1,939 located). **M1:** pooled TTH model + per-province desk validation done. **M2 + R2:** done for the 8 provinces. **Sensitivity + handoff:** done. **School siting:** done with the official schools, HCP 7–12 demand and school EARI per province (same tier-agnostic matrix). **Constraints:** protected area + JRC 100-year flood excluded; forest/river/500-year flood flagged. **Capacity:** relative pressure diagnostic added; real beds/staff/classrooms are still missing. **PostGIS/API:** TTH-wide, verified end-to-end. **Dashboard:** TTH-wide region, province/commune scopes, 3,017 douars. **Next:** HCP data response, field validation and final pitch.

The research core and PostGIS/API stack are complete for the TTH region. What remains is capacity/tenure data, field validation and the final pitch — not more model tuning.
