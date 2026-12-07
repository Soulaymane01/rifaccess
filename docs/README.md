# Documentation

_Last documentation audit: 2026-12-08._

## Start here

| Document | What it is | Scope |
|---|---|---|
| **[../RUN_GUIDE.md](../RUN_GUIDE.md)** | **Launch and demo guide for the jury**: Docker, frontend-only, 5-minute demo, PWA, tests, troubleshooting | TTH product |
| **[canonical-numbers.md](canonical-numbers.md)** | **Single source of truth for numbers**: TTH product vs Chefchaouen pilot, sources, mistakes to avoid | Both |
| **[../dashboard/README.md](../dashboard/README.md)** | Dashboard routes, data, PWA, mobile, code structure, limitations | TTH product |
| **[tth-ml-scaleup.md](tth-ml-scaleup.md)** | TTH-wide scale-up: 8 provinces, pooled M1, R1/M2/R2, school siting, handoffs | TTH product |
| **[final-report.md](final-report.md)** | Final report: findings, trade-off, limits, 10-minute pitch outline | **Chefchaouen pilot** |
| **[summary one-pager](one-page-brief.md)** | One-page decision brief for the regional directorate | **Chefchaouen pilot** |

> **Two scopes, one rule:** use the **TTH product** numbers for impact and the
> **Chefchaouen pilot** numbers for methodological validation. Never mix them
> on the same slide. See [canonical-numbers.md](canonical-numbers.md).

---

## Method, data and validation

| Document | What it is |
|---|---|
| **[data.md](data.md)** | Data inventory, direct links, first findings and Week 1 tasks |
| **[data-verification.md](data-verification.md)** | Geoinfo bundle verification: 33/33 structural checks, differences, canonical-data decision |
| **[desk-validation.md](desk-validation.md)** | R1/M1 desk validation: confidence sensitivity, HCP correlation, rank stability, equity |
| **[geo-handoff.md](geo-handoff.md)** | Geo Lead handoff: completed outputs (Stages 02–05c), schemas, role guidelines and data sharing |
| **[geo-constraints-schools-capacity.md](geo-constraints-schools-capacity.md)** | Stage 05c: 511-site OSM constraints, 151 official MENPS schools (142 located), school access and health capacity |
| **[capacity.md](capacity.md)** | What capacity data exists (almost none) and the relative pressure diagnostic |
| **[engineering-evidence.md](engineering-evidence.md)** | Why LightGBM, why MCLP, model/algorithm comparisons and executed notebooks |
| **[m1-baseline.md](m1-baseline.md)** | M1 baseline: features, spatial CV, intervals, SHAP and limits |
| **[m2-siting.md](m2-siting.md)** | M2 candidate sites, suitability model and optimizer |
| **[r2-scenarios.md](r2-scenarios.md)** | R2 investment scenarios: 4/8/12M × 60/90/120, efficiency vs equity |
| **[school-siting.md](school-siting.md)** | Primary-school extension: 30-min gap, school M2 and R2 trade-offs |
| **[sensitivity.md](sensitivity.md)** | R1/R2 sensitivity: what is robust, what is scenario-dependent |
| **[index-spike.md](index-spike.md)** | Old R1 score vs EARI: method, comparison, equity groups and R2 impact |
| **[system-report.md](system-report.md)** | Chefchaouen pilot end-to-end technical report: data, M1/R1, M2, R2 decision layer, validation and improvement roadmap |
| **[final-report.md](final-report.md)** | Chefchaouen pilot report: findings, trade-off, limits and pitch outline |
| **[one-page-brief.md](one-page-brief.md)** | Chefchaouen pilot one-page brief for the regional directorate |
| **[../output/handoff/README.md](../output/handoff/README.md)** | Dashboard/API handoff contract (schema v1.6.0) |

---

## RAG backend

| Document | What it is |
|---|---|
| **[rag-backend.md](rag-backend.md)** | Phase 2 overview: architecture, capabilities, safety, run and limitations |
| **[rag-api.md](rag-api.md)** | Full API/SSE reference, schemas, error codes and client examples |
| **[rag-operations.md](rag-operations.md)** | Run/stop, ports, env vars, model management, data refresh, sessions, troubleshooting |
| **[rag-evaluation.md](rag-evaluation.md)** | 32-question evaluation, tool/mode checks, how to add cases |
| **[rag-development.md](rag-development.md)** | Code map, router precedence, adding intents/tools/knowledge, safety invariants |
| **[rag-data-contract.md](rag-data-contract.md)** | Tables, columns, current scope counts, map focus and refresh behaviour |

---

## Architecture

| Document | What it is |
|---|---|
| **[architecture/rifaccess-system-architecture.md](architecture/rifaccess-system-architecture.md)** | Detailed method and architecture: GIS, M1/R1, M2/OR/R2, validation, ethics |
| **[architecture/history.md](architecture/history.md)** | What the original plan and whiteboard proposed, what changed, and what was archived |

---

## Guides

| Document | What it is |
|---|---|
| **[../RUN_GUIDE.md](../RUN_GUIDE.md)** | How to run and demo the project (jury-facing) |
| **[guides/rifaccess-simple-guide.md](guides/rifaccess-simple-guide.md)** | Plain-language guide, 7 pages |
| **[guides/rifaccess-simple-guide.pdf](guides/rifaccess-simple-guide.pdf)** | The same guide as a PDF |

---

## Plan

| Document | What it is |
|---|---|
| **[plan/rifaccess-plan.md](plan/rifaccess-plan.md)** | Original four-week plan |
| **[plan/coding-plan.md](plan/coding-plan.md)** | Current coding-only plan after the geoinfo handoff (no field work) |
| **[plan/m2-dependency.md](plan/m2-dependency.md)** | The site × douar matrix needed by R2: exact request to Geo/Platform |

---

## Visuals

| File | Audience |
|---|---|
| **[visuals/rifaccess-village-story.png](visuals/rifaccess-village-story.png)** | Non-technical |
| **[visuals/rifaccess-technical-map.png](visuals/rifaccess-technical-map.png)** | Technical |
| **[visuals/rifaccess-geo-toolkit.png](visuals/rifaccess-geo-toolkit.png)** | Learning GIS |
| **[visuals/rifaccess-plan.png](visuals/rifaccess-plan.png)** | Team |
| **[visuals/rifaccess-visual-pack.pdf](visuals/rifaccess-visual-pack.pdf)** | All four on A3 pages |

Each visual also exists as `.svg` (editable) and `.pdf` (one page).

---

## Archive

The superseded originals — the first combined plan, the whiteboard photos, the original source notes and the earlier one-page overview — are stored **outside the repository** at:

```text
/home/soulaymane/dev/Hackathons/datathon-docs/
```

They are not tracked by git. See [architecture/history.md](architecture/history.md) for what each file was and why it was replaced.
