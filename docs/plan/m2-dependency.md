# M2 dependency — site × douar travel-time matrix

> **Final pilot matrix:** the validated R2 run uses **511 candidate sites × 580
> located douars = 296,380 rows** (474 eligible after constraints). See
> `../r2-scenarios.md`. The 414,216-row request below is the historical first
> request and is kept as an audit trail.

**Status:** **RESOLVED 2026-11-24.** Matrix received from Geo: 414,216 rows
(523 × 792), no missing values; validation gate **0.0024 min** median difference
vs Stage 05. R2 results: `../r2-scenarios.md`. The request below is kept as
history.

---

## Why we need it

The M2 suitability model is done: 523 candidate sites scored. The optimizer must
choose a portfolio under a budget and equity rule. That requires the travel time
from every candidate site to every douar, using the **same two-leg logic as
Stage 05** (walk to the road, then drive), not straight-line distance.

We already have:

- `data/interim/candidate_sites_chefchaouen_scored.parquet` — 523 sites with `site_id`.
- `data/interim/douars_geolocated.parquet` — 792 douars with `douar_code`.
- `data/interim/douars_access_chefchaouen.parquet` — existing access and demand.

The optimizer expects:

```
data/interim/chefchaouen_site_douar_times.parquet
columns:
  site_id          str
  douar_code       str
  time_winter_min  float   # health-centre tier, winter moderate
  time_summer_min  float   # optional
```

523 × 792 = **414,216 rows**. That is small.

---

## Three acceptable ways to provide it

### Option A — the matrix (preferred)

Compute the matrix with the Stage 05 two-leg function:

- origin: each of the 523 candidate sites;
- destination: each of the 792 douars;
- service tier: `health_centre`;
- season: `winter_moderate` (and summer if easy);
- output: `data/interim/chefchaouen_site_douar_times.parquet`.

### Option B — the road graph edges

Save the edges from `build_road_graph_and_gateways`:

```
data/interim/chefchaouen_road_edges.parquet
columns:
  u, v            int     # gateway node ids (both directions)
  length_m        float
  speed_kmh       float
  is_paved        bool
  elevation_m     float
```

We will build the matrix ourselves. The gateway points already exist:
`data/interim/chefchaouen_gateways.parquet`.

### Option C — the sparse graph

Save the Stage 05 `graphs` dict:

```
data/interim/chefchaouen_graph_summer.npz
data/interim/chefchaouen_graph_winter_moderate.npz
data/interim/chefchaouen_graph_winter_severe.npz
data/interim/chefchaouen_graph_length_m.npz
```

plus a `gateway_id -> row/col` mapping (the gateway table already has
`gateway_id`). We will compute the matrix.

---

## Important

- **Do not rebuild the 2.9 h graph if it is still in memory.** Save it once.
- If you must rebuild, save the edges this time; it unblocks M2 and any later
  scenario.
- The matrix must use the Stage 05 network and the same winter factors. A
  straight-line or Euclidean matrix is not acceptable for the final R2.
- If only a screening matrix is possible, label it `screening`; we will present
  it as a prototype, not a decision-grade result.

---

## Fallback if the matrix is not available

We can build a **screening matrix** from the OSM road network with a coarser
graph, but it will not exactly match R1. Use it only for a prototype and label
it clearly.

---

## Message to send

> We need the Stage 05 site×douar travel-time matrix for M2. We have 523
> candidate sites (`site_id`) and 792 douars (`douar_code`). Can you either:
> (A) compute `data/interim/chefchaouen_site_douar_times.parquet` with
> `site_id, douar_code, time_winter_min` (health-centre tier, winter moderate),
> or (B) save the road-graph edges (`u, v, length_m, speed_kmh, is_paved,
> elevation_m`) so we can compute it? If the graph is still in memory, please
> save the edges; don’t rebuild the 2.9 h graph. Needed by Nov 26.
