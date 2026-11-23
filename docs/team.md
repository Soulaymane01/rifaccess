# Team — 4 people, one critical path

Four owners, one shared system. The access engine is the heaviest task, so two people protect it. The convoy is **not** a role: it is an optional add-on after R1 + R2.

## The four roles

| Name | Codename | Role | Owns | Backup |
|---|---|---|---|---|
| **Mohamed** | **Geo** | Geospatial & Data Lead | Data ingestion, CRS, douar geolocation, cost surface, access engine | Platform |
| **Soulaymane** | **ML** | ML & Optimization Lead + **Team Lead** | Feature store, M1/R1, M2, MCLP/p-median, validation and sensitivity | Geo |
| **Taha** | **Platform** | Platform & Backend Lead | Repo, pipeline, PostGIS, API, deployment, reproducibility, data quality gates | Geo |
| **Rim** | **Product** | Product & Frontend Lead | Dashboard, MapLibre, UX, narrative, pitch, visual design | ML |

**Team lead:** Soulaymane (ML). The lead owns scope, the feature freeze and the final merge decision.

**Why this split:** the whiteboard had five roles (frontend, backend, design, ML ×2). With four people, design is folded into Product, and the second ML role becomes the ML/OR owner. Geo and Platform are deliberately paired on the access engine, because that is where most of the schedule risk sits.

## RACI

R = responsible, A = accountable, C = consulted, I = informed.

| Workstream | Geo | ML | Platform | Product |
|---|---|---|---|---|
| Data download, manifest, licences | **R** | I | **A** | I |
| Commune crosswalk and boundaries | **R** | I | **A** | I |
| Douar geolocation | **R** | C | C | I |
| Cost surface and access engine | **R** | C | **A** | I |
| Feature store | C | **R** | **A** | I |
| M1 and R1 | C | **R** | **A** | I |
| M2, optimizer and R2 | C | **R** | **A** | I |
| Dashboard, API and scenario UI | I | C | **A** | **R** |
| Validation and sensitivity | C | **R** | C | I |
| Report, demo and pitch | C | C | C | **R** |
| Repo, CI and reproducibility | C | I | **R** | I |

## Weekly focus

| Week | Geo | ML | Platform | Product |
|---|---|---|---|---|
| **1 — Data** | Download, CRS, commune crosswalk, douar geolocation, pilot province | Read the architecture; define R1/R2 contracts; list features; validation plan | Repo, downloader, PostGIS, CI, data checks | Wireframes, map stack, story, visual identity |
| **2 — R1** | Cost surface, walk + drive, E2SFCA, first surfaces | Feature store, M1 baseline, R1 output | API skeleton, feature store, data quality gates | Map v0, village card, reasons |
| **3 — R2** | Support surfaces, quality checks, pilot review | Candidate sites, M2, MCLP/p-median, R2 | Integrate API, scenarios, deploy | Scenario UI, budget slider, one-page brief |
| **4 — Proof** | Maps and data for the report | Sensitivity, validation, model cards | Reproducibility, report data, final deploy | Pitch, report layout, rehearsal |

## First 48 hours

| Person | Do this first | Deliverable |
|---|---|---|
| **Geo** | Inspect the HCP douar and facility schemas; list the CRS; draft the douar geolocation methods | A one-page data/geo note |
| **ML** | Read the architecture; write the R1 and R2 JSON contracts; list the features | `docs/contracts.md` |
| **Platform** | Run the downloader; run `make data-check`; set up PostGIS and CI | A reproducible repo with data status |
| **Product** | Wireframe the four screens; choose MapLibre; draft the 10-slide story | A clickable wireframe and a storyboard |

## Collaboration rules

- **Daily 15-minute standup.** What I did, what I will do, what blocks me.
- **One shared `main`.** Feature branches; one review before merge.
- **Data changes** require a manifest update and `make data-check`.
- **Model changes** require a model card and a metric, not only a notebook.
- **Decisions** are logged in `docs/decisions.md` with a one-line rationale.
- **Feature freeze** at the end of Week 3. After that, fix and explain.
- **Pairing:** Geo + Platform on the access engine; ML + Platform on R2; Product + ML on the dashboard.

## Skills ramp

| Person | Learn first | When | Resource |
|---|---|---|---|
| **Geo** | QGIS, CRS, GDAL, GRASS `r.walk` | Week 1 | `visuals/rifaccess-geo-toolkit.png` |
| **ML** | LightGBM, SHAP, OR-Tools | Week 1–2 | Architecture doc, Section 6–7 |
| **Platform** | DuckDB, PostGIS, FastAPI | Week 1 | `docs/data.md`, `pipelines/README.md` |
| **Product** | MapLibre, deck.gl, Figma | Week 1 | Prototype screens |

## What success looks like

- One person can explain the whole flow without notes.
- Two people can run the pipeline end to end.
- The dashboard works without its author in the room.
- The data manifest is complete and reproducible.
- The pitch is a story about a village, not a feature list.

## What we deliberately do not do

- No separate "design" role: Product owns it.
- No separate "convoy" owner: R3 is an optional add-on.
- No fifth ML model: two models and one optimizer are enough.
- No production infrastructure: a reproducible demo is the goal.
