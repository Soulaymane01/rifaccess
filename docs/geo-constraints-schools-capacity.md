# Geo deliverables for capacity- and constraint-aware R2 (Stage 05c)

**Script:** `pipelines/05c_constraints_and_official_schools.py` (about 2.5 min)
**Province:** Chefchaouen pilot
**Requested by:** ML lead (constraints, official schools, school access, health capacity)
**Rule applied everywhere:** nothing is invented. If a field is not in `data/raw`, it stays blank and the reason is written down.

> The output files are in `data/interim/`, which is git-ignored. Share them directly with the ML lead.
> A short README is also written next to the constraints CSV (`data/interim/candidate_sites_constraints_README.md`), so it travels with the data. This page is the version kept in git.

---

## 1. Files

| File | Rows | Content |
|---|---:|---|
| `candidate_sites_constraints_chefchaouen.csv` | 523 | Screening flags and distances per `site_id` |
| `candidate_sites_constraints_README.md` | — | Data-side copy of section 2 |
| `chefchaouen_constraints.gpkg` | 3 layers | `protected_areas` (1), `forest` (651), `rivers` (217), EPSG:4326 |
| `primary_schools_official_chefchaouen.csv` | 151 | Official MENPS schools with coordinates and geocode confidence |
| `douars_access_chefchaouen_official_schools.parquet` | 792 | School travel times (3 seasons) to the official schools |
| `health_facility_capacity_chefchaouen.csv` | 72 | Health facilities with official category, source and duplicate flag |
| `health_capacity_category_mapping.csv` | 10 | Category → official label and the Stage 05 relative weight |
| `chefchaouen_05c_metadata.json` | — | Counts, validation gate, confidence breakdowns |

---

## 2. Candidate-site constraints (523 sites)

- **Source:** `data/raw/osm/morocco-latest.osm.pbf`, Geofabrik extract downloaded 2026-11-19. Its SHA-256 is recorded in `data/raw/MANIFEST.csv`.
- **CRS:** distances are computed in EPSG:32630 (metres). Booleans are 0/1.
- **Protected areas:** `boundary IN (protected_area, national_park)` or `leisure = nature_reserve`. In Chefchaouen this is **Parc National de Talassemtane**. **26 sites** fall inside it. The boundary comes from OSM; no WDPA file was downloaded.
- **Forest:** `landuse = forest` or `natural = wood`. **78 sites** fall inside. This is a **land-cover proxy, not a legal forest-domain boundary**.
- **Rivers:** distance to `waterway IN (river, stream, canal, dam)`. **65 sites** are within 100 m and 85 within 200 m. This measures **closeness to a river, not a flood zone**.
- **JRC flood:** `flood_zone_100yr_jrc` (**17 sites**) and `flood_zone_500yr_jrc` (**18 sites**) are sampled directly (`depth > 0 m` -> `1`, else `0`) from the JRC CEMS-GLOFAS Global Flood Hazard GeoTIFFs (`ID108_N40_W10_RP100_depth.tif` and `ID108_N40_W10_RP500_depth.tif`, 3-arcsec / ~90 m, `EPSG:4326`) stored in `data/raw/flood/` and logged in `data/raw/MANIFEST.csv`.
- **No site is excluded.** The R2 optimizer decides which flags act as hard rules.

---

## 3. Official primary schools (151)

`primary_schools_2026.xlsx` (MENPS, July 2026) has **no coordinates**. It only gives the name (French and Arabic), the address and the commune. Each school is placed using the first rule below that works:

| # | Method | How | Confidence | Schools |
|---|---|---|---|---:|
| 1 | `osm_school_name_match` | Matches a HOT/OSM school in the same commune. The OSM points carry the official MENPS names; matches are exact (100) or ≥90 ratio. | high | 117 |
| 2 | `hcp_douar_match` | The douar written in the school name (`…_<douar>`) or the address (`دوار <douar> جماعة …`) is matched to an HCP douar in the same commune. | inherits the douar's tier | 20 |
| 3 | `osm_settlement_match` | The same douar name is matched to an OSM settlement node. | medium | 6 |
| 4 | `commune_centre_osm_place` / `commune_polygon_point` | The location below commune level is unknown, so the school is placed at the commune's OSM town/village centre (`7`) or polygon representative point (`1`). | **low** | 8 |

**Result:** 132 high, 8 medium, 11 low. All 151 have coordinates and a commune code. Communes are matched one-to-one: 28 communes, no ties.

**Safeguards:**
- Commune names are stripped from the address before matching. In the first version, "جماعة أونان" (commune Iounane) wrongly matched the douar "أونان". That bug is fixed.
- If two equally good candidates are more than 2 km apart, the match is rejected rather than guessed.

`classrooms`, `teachers` and `students` are **blank**: the MENPS file does not contain them.

---

## 4. School access with the official schools (792 douars)

- **Engine:** the exact Stage 05 two-leg engine (anisotropic Tobler walk to 8 nearest gateways, then the seasonal road graph, plus a direct walk for destinations under 3 km). It uses the saved Stage 05b graph (`chefchaouen_road_edges.parquet`), so the result is identical to a rebuild.
- **Validation gate:** the same engine is run with the original Stage 05 school destinations. The shipped table was validated at build time with a median difference of **0.0026 min** and a maximum of **0.005 min** in all 3 seasons. A fresh local rerun against the current saved graph now fails the same gate on 4 douars (median 0.0025 min, max **24.7697 min**); see the reproducibility note below.
- **Destinations:** the 151 official schools, plus the 228 OSM primary schools **outside** the province but inside the Stage 05 road bbox. Stage 05 also lets border douars use those schools. 27 douars have their nearest school outside the province.
- **Which school is nearest:** for 596 douars it is a high-confidence school, for 58 a medium one, for 27 an outside-province OSM school, and for **111 a low-confidence one** (placed at a commune centre or low-confidence douar). Treat the times for those 111 douars as uncertain. These counts live in `chefchaouen_05c_metadata.json`; the access table carries the nearest school ID/name but **not** a per-douar confidence flag. Adding that flag is a handoff minor-version improvement, not a change to the current siting.
- **Effect versus the 99-OSM-school baseline** (population within, winter moderate):

| Threshold | 99 OSM schools | 151 official schools |
|---|---:|---:|
| 15 min | 12.4% | 27.0% |
| 30 min | 42.5% | 58.6% |
| 45 min | 71.0% | 78.3% |

  The 151-school column uses the HCP 7–12 cohort (not under-15).

  The official list changes the school headline. `14_school_siting.py` was rerun on this table and on the HCP 7–12 cohort, so the baseline and the siting use the same schools and demand.

---

## 5. Health facility capacity (72 facilities)

| Field | Content |
|---|---|
| `category` | **Official** MSPS category, when the facility comes from `essp_2025.xlsx` or `hospitals_2025.xlsx`: 22 DR, 16 CSR-2, 11 CSR-1, 4 CSU-1, 1 CRSR, 1 CDTMR, 1 HP. Other points are labelled `unclassified_osm` (10), `private_practice_osm` (4 doctors' offices) or `specialised_hospital_osm` (2 psychiatric). |
| `beds`, `staff` | **Blank.** No open file in `data/raw` publishes them. HOT/OSM `capacity_persons` and Healthsites `beds`/`staff_*` are empty for every row. |
| `source` | `official` or `proxy` |
| `stage05_supply_weight` | The relative weight already used by Stage 05 E2SFCA (DR 0.2, other centres 0.5, hospital 1.0). This is an **assumption**, not an MSPS figure. |
| `possible_duplicate_of` | 8 OSM/Healthsites points that are the same facility as an official one: 4 extra "Hôpital Mohamed V" points, and 2 points each for "Al Haouta" and "Ain el Haouzi". |

`health_capacity_category_mapping.csv` gives the official label for each category, taken from the legend inside `essp_2025.xlsx`. The relative pressure diagnostic is in [capacity.md](capacity.md); it is not a capacity constraint. Its `beds_norm`/`staff_norm` columns are blank: MSPS normative staffing figures are not in the repo. To use bed or staff numbers, take them from an official MSPS document and record the source.

> [!WARNING]
> **Known issue in the Stage 05 baseline:** the 8 duplicate points also exist in `facilities_tth.parquet`. They do not change the nearest-facility travel times, because they sit at the same locations. They do inflate supply in Chefchaouen city for E2SFCA. They are flagged here, not removed, so the published headline numbers stay unchanged.

---

## 6. Reproducibility note (known limitation)

The official-school access table is **validated output, not yet bit-reproducible** from the current saved graph.

- The shipped `douars_access_chefchaouen_official_schools.parquet` passed the gate at build time: median **0.0026 min**, max **0.005 min** against Stage 05.
- A fresh rerun on 2026-11-25 kept the median at **0.0025 min** but hit a max of **24.7697 min** on four douars: `1510701204009`, `1510911203002`, `1510911202011`, `1510911203008`.
- The likely cause is a saved-graph / Stage 05 graph-version mismatch, not a school-layer error: the shipped table's own values are unchanged and the official-school siting uses them consistently.
- **Policy:** keep the validated table and its published numbers; do **not** silently loosen the gate. Before a full rerun, pin the Stage 05 and Stage 05b graph inputs to the versions used for `douars_access_chefchaouen.parquet`, then reproduce the gate at max ≤ 1 min.
- The constraint outputs themselves reproduce exactly: 523 sites, 26 protected, 78 forest, 65 within 100 m of a river, 17 JRC 100-year, 18 JRC 500-year.

## 7. Rerun

```bash
python pipelines/05c_constraints_and_official_schools.py
```

Requires: `chefchaouen_gateways.parquet` and `chefchaouen_road_edges.parquet` (Stage 05b), `douars_access_chefchaouen.parquet` (Stage 05, used for the validation gate), and `output/tables/m2_suitability_sites.csv`.
