# History — what changed, and what was archived

This document records the first version of the project and explains why the current architecture replaced it. The original files are **not** in the repository; they are stored at:

```
/home/soulaymane/dev/Hackathons/datathon-docs/
```

## 1. The original combined plan

The first file, `rifaccess-sihamap-combined-plan (1).md`, merged two ideas:

- **RifAccess** — a terrain-aware access engine for the Rif: cost surface, walking time, seasons, two-leg trips.
- **SihaMap** — a health-access layer: capacity-aware access and facility placement.

Its structure was:

| Layer | Content |
|---|---|
| A — Access engine | Cost surface, Tobler walking speed, least-cost path, winter scenarios |
| B — Health and services | Two-leg trip to school, health centre and hospital; E2SFCA; vulnerability |
| C — Decision | Priority score, simulators, p-median/maximum coverage, comparison of interventions |

It set the right instincts: real travel time, seasons, the Isolation Gap, honest limitations. It was written as a project plan, not as a system design.

## 2. The whiteboard

The two photos (`WhatsApp Image ...`) show the first system sketch:

```
DATA + MAPS
   ↓
  ML
   ↓
one village → isolation 1/0 → recommendation H + S → R1
   ↓
multi-village + terrain + weather → M2 → where to build → R2
   ↓
build / place / mobile convoy / roads
```

Roles on the board: frontend, backend, design, ML ×2.

## 3. What we changed

| Whiteboard / first plan | Current design | Why |
|---|---|---|
| M1 outputs `isolated = true/false` | M1 estimates access, isolation score, need vector, reasons and uncertainty; the flag is a transparent policy rule | There is no ground truth for "isolated"; a boolean is not decision-grade |
| M1 recommends "hospital + school" per village | Need vector by service tier: primary, collège, health centre, hospital referral, convoy, road | A douar is not the planning unit for a hospital |
| M2 outputs where to build | M2 scores site suitability; an OR optimizer (MCLP / p-median) selects the portfolio | Placement is a constrained combinatorial problem, not coordinate regression |
| "Close to all villages equally" | Efficiency + equity, with three plans and a Pareto frontier | Equal distance is impossible and not the right goal |
| Universal 2-hour walking rule | Tiered thresholds by service and mode; adjustable policy parameters | A hospital and a primary school are not the same service |
| Convoy inside R2 | R3, optional add-on | A convoy is routing/scheduling, not siting |
| HCP douar table treated as if it had coordinates | Explicit geolocation pipeline with confidence tiers | The file has no coordinates |
| Per-village Dijkstra × 3,020 | Multi-source accessibility surfaces per season | A handful of raster passes, not 3,020 routing problems |

The data work then added a fact the first plan did not know: **the HCP douar file contains six distance columns** (paved road, carrossable road, primary school, collège, lycée, health centre/hospital). They are now a validation layer, not a replacement for the access engine. See `../data.md`.

## 4. What was archived

| File | What it was | Why archived |
|---|---|---|
| `rifaccess-sihamap-combined-plan (1).md` | First combined project plan (v2.0) | Superseded by the architecture doc and the four-week plan |
| `WhatsApp Image 2026-11-17 at 12.23.43 PM.jpeg` | Whiteboard photo | Historical; the design is summarized above |
| `WhatsApp Image 2026-11-17 at 12.23.44 PM.jpeg` | Duplicate whiteboard photo | Historical |
| `sources.md` | First verified source notes (French) | Superseded by `../data.md` and `../../config/sources.json`; the content is incorporated |
| `rifaccess-one-page-explainer.svg/png/pdf` | Earlier one-page overview with R3 as a core stage | Superseded by the technical map + village story, where R3 is optional |
| `rifaccess-one-page-explainer-A3.pdf` | A3 version of the earlier overview | Same |

## 5. Where the current documents live

| Topic | Document |
|---|---|
| Data inventory and findings | `../data.md` |
| Team and RACI | `../team.md` |
| Decision log | `../decisions.md` |
| Detailed method | `rifaccess-system-architecture.md` |
| Plain-language guide | `../guides/rifaccess-simple-guide.md` |
| Four-week plan | `../plan/rifaccess-plan.md` |
| Visual set | `../visuals/` |

The archive is outside the git repository. Do not add it back; if a file is needed, copy the relevant content into `docs/`.
