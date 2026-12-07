# Decisions log

> **Scope:** pilot-era decisions (Chefchaouen). The TTH scale-up and its current numbers are in [tth-ml-scaleup.md](tth-ml-scaleup.md) and [canonical-numbers.md](canonical-numbers.md).

One line of rationale per decision. A decision without a reason is not closed.

## Accepted

| ID | Decision | Rationale | Date |
|---|---|---|---|
| D-001 | Core flow is **Data → GIS → M1/R1 → M2 + OR/R2 → planner**. R3 convoy is an optional add-on. | The core must work without the convoy; R3 is an interim response, not a dependency. | 2026-11-19 |
| D-002 | Use **OSM `admin_level=8`** as the primary commune layer; GADM is a fallback only. | OSM has 146 communes for TTH; GADM 4.1 uses the old 16-region split and matches only 100. | 2026-11-19 |
| D-003 | Treat the **HCP douar distances** as a validation layer, not as ground truth. | They are self-reported averages without coordinates or route geometry; useful for bias checks, not for routing. | 2026-11-19 |
| D-004 | Fuse **official facility lists + HOT/OSM + Healthsites**; do not use one source alone. | Official lists have names but no coordinates; OSM points are urban-biased; Healthsites has geometry but empty capacity fields. | 2026-11-19 |
| D-005 | Store in **EPSG:4326**, compute in **EPSG:32630**. | Degrees are not metres; all distance and cost work must be metric. | 2026-11-19 |
| D-006 | Use **Python 3.11** for the geo environment; the system Python is for downloads. | Python 3.14 lacks stable wheels for the full geo stack; 3.11 has them. | 2026-11-19 |
| D-007 | Do **not** download heavy rasters until the access engine needs them. | WorldCover/Overture are multi-GB; the pilot cost surface can start with the DEM and a uniform land-cover factor. | 2026-11-19 |
| D-008 | Pilot province is **Chefchaouen** (792 douars, 28 communes). | Highest mountain relief and worst baseline health distance (9.1 km median, 20.5 km P90); gives the strongest Isolation Gap story. | 2026-11-22 |
| D-009 | Team roles: **Soulaymane** (ML + team lead), **Mohamed** (Geo), **Taha** (Platform), **Rim** (Product). | Four owners, one critical path; Geo and Platform pair on the access engine. | 2026-11-23 |
| D-010 | Merge PR #1 as the **Chefchaouen pilot baseline**; performance and HCP correlation are follow-ups. | Stages 02–05 reproduce and the headline metrics match; the road-graph build is too slow for full TTH. | 2026-11-23 |
| D-011 | M1 is a **surrogate** for the GIS; use GroupKFold by commune and calibrated intervals. | Random CV leaks neighbouring douars; raw quantile intervals under-cover (43% vs 80%). | 2026-11-23 |
| D-012 | The **geoinfo bundle is verified**; the local `data/interim` remains the ML working copy, while the bundle is the shared reference. | Structural checks pass and headline metrics match after the zero-fallback revision; see `data-verification.md` for the final 33/33 check count. | 2026-11-28 |
| D-013 | **Field visits and interviews are not possible**; all validation is desk-based. | Constraint. Use HCP distances, confidence tiers, sensitivity, backtesting and satellite spot checks; label results "desk-validated". | 2026-11-24 |
| D-014 | Report R1 with **high-confidence-only** and **all-located** variants; use high-confidence for primary claims. | Medium tier has a larger winter gap (40.5 pp vs 22.7 pp) and a wider M1 interval; top-20 overlap is 18/20 once unlocated douars are removed. | 2026-11-28 |
| D-015 | R2 **primary siting uses all 580 located demand points**; high-confidence-only is a sensitivity. R1 claims remain high-confidence (D-014). | Excluding the 126 medium-confidence douars removes **50,213 located people** and shrinks the 60-min gap from 38,534 to ~27,300, but hides part of the most isolated population. Siting is population coverage, not a location claim; unlocated douars are reported separately. | 2026-11-28 |
| D-016 | M2 candidate sites: **1 km grid**, slope ≤15%, road ≤2 km, population within 5 km ≥1,000; suitability is a **presence prior**, not optimality. | 511 feasible sites, 33 located health centres; spatial AUC 0.934 / AP 0.650. | 2026-11-28 |
| D-017 | R2 uses the **Stage 05 site×douar matrix**; no Euclidean substitute for the final result. | Matrix regenerated 2026-11-28: 296,380 rows (511 × 580), no missing, validation gate 0.0023 min; see `r2-scenarios.md`. | 2026-11-28 |
| D-018 | R2 scenarios use **4 M MAD per health centre**, one site per commune, 4/8/12 M budgets and 60/90/120 min thresholds. | Costs are assumptions; one site per commune avoids duplicate facilities; 60 min is the binding threshold. | 2026-11-24 |
| D-019 | The M2 presence score is **descriptive, not a gate** for new sites. | It is near zero for most unbuilt sites; feasibility filters and the coverage optimizer drive the selection. | 2026-11-24 |
| D-020 | R2 results are reported as **scenario options**, not fixed coordinates; sensitivity is one-factor-at-a-time. | The trade-off direction is robust but sites move with ±15 min and lumpy costs; see `sensitivity.md`. | 2026-11-24 |
| D-021 | The dashboard/API consumes `output/handoff/` schema **v1.6.0**, not `data/interim`. | Stable columns, no BOM, 792 villages (580 located) / 27 communes / 27 health + 27 school plans; see `output/handoff/README.md`. | 2026-11-28 |
| D-022 | School siting reuses the **tier-agnostic** Stage 05b site×douar matrix; no school-tier matrix is required. | The matrix is pure site↔douar travel time; health centres only appear in the validation gate. | 2026-11-24 |
| D-023 | School demand is the **under-15 population** (proxy); policy threshold **30 min**; **2 M MAD per school [ASSUMPTION]**; balanced = midpoint of efficient and equity-first equity coverage. | HCP publishes only under-15/60+ shares; a fixed 50% equity floor is non-binding for schools. | 2026-11-24 |
| D-024 | MCLP `equity_first` uses a **two-stage lexicographic solve**, not a composite objective; plan tables carry `demand_confidence`. | Avoids int64 overflow on regional demand; makes the all-demand vs high-confidence sensitivity explicit. | 2026-11-25 |
| D-025 | The EARI spike is **not yet production R1**; the old score remains the reference. Recommended R2 equity group is **vulnerability ∩ EARI**. *(Superseded by D-026; current figures are Spearman 0.876 and 29 douars / 9,697 people.)* | EARI adds season/capacity without overturning the ranking; the intersection targets double-disadvantaged douars while preserving the equity trade-off. | 2026-11-28 |
| D-026 | **Adopt EARI as the R1 priority/display index** and use **vulnerability ∩ EARI** as the R2 **health** equity group. The old isolation score stays as the reference. | Spike: Q5 baseline 81.6% covered vs intersection 29.9%; intersection preserves the R2 trade-off while focusing it on 29 douars / 9,697 people. Handoff schema 1.6.0 carries EARI, `equity_group` and constraint flags. | 2026-11-28 |
| D-027 | R2 **excludes protected areas and the JRC 100-year flood zone** by default; forest, river-proximity and 500-year flood are flags. | 20 protected + 17 flood-100 sites excluded; 474 of 511 health sites eligible. Flags remain in the handoff for audit. | 2026-11-28 |
| D-028 | School R2 uses a **school EARI** and the **primary-age need ∩ school EARI** equity group; the official 151 MENPS schools, official school access table and HCP 7–12 cohort replace the 99 HOT/OSM and under-15 proxies. | Official baseline **62.6%** at 30 min; **13,383** located children beyond; school EARI group **35 douars / 1,653 children**. Classroom/teacher capacity is not available and is omitted, not invented. | 2026-11-28 |

## Open

| ID | Decision | Options | Recommendation | Owner | Needed by |
|---|---|---|---|---|---|
| O-02 | Service thresholds | proposed 30/60/90–120 or custom | Start with the proposal; validate with directorates | Geo + ML | Week 1 |
| O-03 | Facility capacity | Ministry data, proxies, mix | Request data; use proxies with sensitivity | ML | Week 2 |
| O-04 | Douar geolocation | OSM names, building clusters, mix | Mix + confidence tiers + field check | Geo | Week 2 |
| O-05 | M2 scope | suitability only, + demand forecast | Suitability + exact optimizer; no demand forecast in the core | ML | Week 2 |
| O-06 | Convoy in the demo | yes / no | Only if R1 + R2 + dashboard are stable | Product | Week 3 |
| O-07 | Language | FR, AR, EN | FR + AR interface; EN documentation | Product | Week 3 |
| O-08 | Licensing | Ookla NC, OSM ODbL, HCP terms | Avoid NC for a commercial path; attribute ODbL; check HCP terms | Platform | Week 1 |
| O-09 | Validation sample | 20, 40, 100 douars | 30–40, stratified by province and access level | Geo | Week 2 |
| O-10 | Theme framing | existing theme vs proposed | Existing theme: territorial disparities + health/education access | Product | Now |
