# Pipelines — 15 stages

Each stage is a script in this folder. The table is the contract: inputs, outputs, owner. Status is **planned** until the script exists.

| # | Stage | Inputs | Outputs | Owner | Status |
|---|---|---|---|---|---|
| 01 | `01_ingest.py` | `config/sources.json` | `data/raw/`, `MANIFEST.csv` | Platform | done (shell script) |
| 02 | `02_boundaries.py` | OSM PBF, HCP commune table | 146 communes, crosswalk | Geo | done |
| 03 | `03_geolocate.py` | HCP douars, OSM places, building clusters | douar points + confidence | Geo | done |
| 04 | `04_cost_surface.py` | DEM, land cover, rivers, roads | cost rasters (summer/winter) | Geo | done (Chefchaouen pilot) |
| 05 | `05_access.py` | cost rasters, road graph, facilities | access table, surfaces, E2SFCA | Geo + Platform | done (Chefchaouen pilot) |
| 06 | `06_features.py` | access table, HCP, terrain | per-douar feature store | ML | done (Chefchaouen pilot) |
| 07 | `07_m1.py` | feature store | M1 model, R1 table | ML | done (baseline, Chefchaouen) |
| 08 | `08_desk_validation.py` | R1/M1, HCP distances, confidence tiers | desk-validation tables and maps | ML | done (Chefchaouen pilot) |
| 09 | `09_sites.py` | R1, terrain, roads, population | 523 candidate sites | ML | done (Chefchaouen pilot) |
| 10 | `10_m2_suitability.py` | candidate sites, facilities | M2 suitability scores | ML | done (Chefchaouen pilot) |
| 11 | `11_optimize.py` | candidate sites, site×douar matrix, budget | R2 plans, Pareto | ML | done (Chefchaouen pilot) |
| 12 | `12_sensitivity.py` | R2 plans, matrix, demand | 33-run sensitivity tables | ML | done (Chefchaouen pilot) |
| 13 | `13_handoff.py` | R1/M1/R2 + school outputs | stable CSV + JSON contract for the dashboard/API | ML + Platform | done (schema v1.1.0) |
| 14 | `14_school_siting.py` | matrix, official schools, HCP 7–12 demand | school M2 + R2 plans | ML | done (Chefchaouen pilot) |
| 15 | `15_index_spike.py` | R1 times, vulnerability, E2SFCA | old vs EARI comparison, equity groups, R2 test | ML | spike done |
| 16 | `16_school_validation.py` | school access, HCP distance | school-specific desk validation | ML | done |
| 17 | `17_capacity_pressure.py` | facilities, demand | relative capacity-pressure diagnostic | ML | done |
| 18 | `18_engineering_evidence.py` | trained models, matrix | model/algorithm comparison tables | ML | done |

## Design rules

- A stage reads only from `data/` and writes only to `data/interim/`, `data/processed/` or `output/`.
- Every stage is idempotent: rerunning it produces the same outputs.
- Every stage writes a small JSON metadata file with parameters, versions and row counts.
- Notebooks are for engineering evidence and exploration; **the pipeline is the source of truth**.
- The access engine is not "preprocessing": it is a first-class stage.

## The first three scripts to write

1. `02_boundaries.py` — crosswalk the 146 communes to HCP names/codes.
2. `03_geolocate.py` — place the 3,017 douars with confidence tiers.
3. `04_cost_surface.py` — build the pilot cost surface.

Do not start M1 before the access table is trustworthy. M1 is an estimator, not a substitute for geography.
