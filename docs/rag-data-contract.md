# RAG data contract

**Database:** PostGIS `localhost:5433/rifaccess`
**Access:** SQLAlchemy, `default_transaction_read_only=on`
**Handoff schema:** `1.6.0`
**Scope:** Chefchaouen pilot (792 douars), plus TTH entity context

> Related docs: [overview](rag-backend.md) · [API](rag-api.md) ·
> [operations](rag-operations.md) · [evaluation](rag-evaluation.md) ·
> [development](rag-development.md)

---

## 1. Read-only access

Every RAG connection uses a Postgres read-only session:

```
-c default_transaction_read_only=on
```

The service has no insert/update/delete path. It never generates SQL from user
text; every query in `api/rag/tools.py` is fixed and parameterized.

---

## 2. Tables used by the RAG

| Table | Rows | Used for |
|---|---:|---|
| `r1_villages` | 792 | douar profiles, rankings, coverage, comparisons, EARI, M1 interval |
| `r1_communes` | 27 | commune profiles, commune rankings, comparisons |
| `douars_geolocated` | 3,017 | entity index (all TTH douars) |
| `tth_communes` | 146 | entity index (all TTH communes) |
| `facilities_tth` | 1,502 | facility profiles, facility counts, entity index |
| `r2_plans` | 27 | health scenarios |
| `r2_sites` | 54 | health scenario sites |
| `school_plans` | 27 | school scenarios |
| `school_sites` | 54 | school scenario sites |

`output/handoff/manifest.json` is also read for schema/headline metadata.

---

## 3. `r1_villages` — pilot douars

One row per Chefchaouen pilot douar. Key groups:

| Group | Columns used by the RAG |
|---|---|
| Identity | `douar_code`, `douar_name_ar`, `commune_code`, `commune_name_fr`, `province` |
| Geometry / confidence | `lat`, `lon`, `geolocation_confidence` (`high`, `medium`, `unlocated`) |
| Population | `population`, `households`, `vulnerability_pct`, `share_under_15`, `share_60_plus` |
| Access times | `time_health_winter_min`, `time_health_summer_min`, `time_primary_school_winter_min`, `time_college_winter_min`, `time_hospital_winter_min`, `time_road_winter_min` |
| Diagnosis | `isolation_score_winter`, `isolated_flag_winter`, `reasons_winter` |
| EARI | `eari`, `eari_rank`, `eari_top20`, `equity_intersection`, `access_deficit`, `seasonal_penalty`, `capacity_gap` |
| Bundle / burden | `service_bundle` (0–5), `abi_total`, `abi_per_capita` |
| School extension | `school_eari`, `school_eari_rank`, `school_eari_top20`, `school_equity_intersection`, `school_access_deficit`, `school_seasonal_penalty`, `nearest_primary_school_id`, `nearest_primary_school_name` |
| M1 | `m1_pred_winter_min`, `m1_p10_winter_min`, `m1_q90_winter_min`, `m1_interval_width_min`, `m1_residual_min` |

### Unlocated rule

The 212 `unlocated` rows have **null geometry and null Stage 05 times**. They:

- remain in population totals and counts;
- are excluded from time aggregates (coverage, “beyond 60 min”, rankings by time);
- are never treated as `0 min`;
- never receive an invented coordinate;
- are shown as “non localisé” in profiles.

The RAG reports this explicitly in answers.

---

## 4. `r1_communes` — pilot communes

One row per pilot commune (27).

Columns used:

- `commune_code`, `commune_name_fr`
- `douars`, `douars_located`, `douars_unlocated`
- `population`, `population_located`, `population_unlocated`
- `pct_covered_60_winter`, `population_beyond_60_winter`
- `mean_time_health_winter_min`, `mean_eari`
- `equity_intersection_douars`, `equity_intersection_population`
- `mean_school_eari`, `school_equity_intersection_douars`
- `r1_priority_rank`

A commune outside these 27 is reported as outside the pilot, not as “not found”.

---

## 5. Entity tables

### `douars_geolocated` (3,017)

- `douar_code`, `douar_ar`, `commune_fr`, `province_fr`
- `confidence`, `lat`, `lon`, `population`

Used only for entity resolution and outside-pilot context. It is not used for
pilot time aggregates.

### `tth_communes` (146)

- `commune_code`, `commune_name_fr`, `commune_name_ar`, `province`

### `facilities_tth` (1,502)

- `facility_id`, `name`, `type`, `commune_code`, `province`, `source`

Current type counts:

| Type | TTH total | Chefchaouen province | Pilot communes |
|---|---:|---:|---:|
| `primary_school` | 649 | 75 | 51 |
| `college` | 438 | 48 | 34 |
| `health_centre` | 307 | 64 | 47 |
| `hospital` | 108 | 9 | 0 |
| **Total** | **1,502** | — | — |

“Combien de centres de santé dans la base ?” returns the TTH/province/pilot
split, not a coverage statistic.

---

## 6. R2 health scenarios

### `r2_plans` (27)

3 budgets × 3 thresholds × 3 objectives:

- budgets: 4M, 8M, 12M MAD
- thresholds: 60, 90, 120 min
- objectives: `efficient`, `balanced`, `equity_first`

Key columns:

- `plan_id`, `budget_mad`, `threshold_min`, `objective`, `display_name`
- `coverage_before_pct`, `coverage_after_pct`, `coverage_gain_pp`
- `people_reached`, `most_vulnerable_newly_covered`
- `cost_per_person_mad`
- `selected_communes`
- `demand_confidence`, `equity_group`

The equity group is **vulnerability ∩ EARI**, not vulnerability alone.

### `r2_sites` (54)

Selected health sites:

- `plan_id`, `site_id`, `commune_code`, `commune_name_fr`
- `lon`, `lat`, `suitability`
- `cost_mad`
- `constraint_status` (`eligible`, `flagged_near_river_100m`)
- `in_protected_area_osm`, `in_forest_osm`
- `flood_zone_100yr_jrc`, `flood_zone_500yr_jrc`
- `dist_river_m`

Selected sites are scenario options, not construction recommendations.
Protected-area and 100-year-flood sites are excluded by default; forest, river
proximity and 500-year flood are flags.

---

## 7. School scenarios

### `school_plans` (27)

- budgets: 2M, 4M, 6M MAD
- thresholds: 15, 30, 45 min
- objectives: `efficient`, `balanced`, `equity_first`

Key columns:

- `plan_id`, `budget_mad`, `threshold_min`, `objective`
- `coverage_before_pct`, `coverage_after_pct`, `coverage_gain_pp`
- `children_reached`, `vulnerable_children_newly_covered`
- `cost_per_child_mad`
- `selected_communes`

### `school_sites` (54)

Selected school sites + the same constraint audit flags as `r2_sites`.

The school demand uses under-15 population as a proxy for school age.

---

## 8. Current scope snapshot

Values are current as of the `1.6.0` handoff and are exposed by
`/api/v1/health` / the RAG `scope` facts.

| Metric | Value |
|---|---:|
| Pilot douars | 792 |
| Located / unlocated | 580 / 212 |
| Pilot communes | 27 |
| Population total | 349,519 |
| Population located / unlocated | 263,831 / 85,688 |
| People beyond 60 min | 38,534 |
| Coverage among located | 85.4% |
| Confidence high / medium / unlocated | 454 / 126 / 212 |
| EARI mean | 18.19 |
| EARI top 20% | 116 douars |
| Vulnerability ∩ EARI | 29 douars / 9,697 people |
| R1 gap all / high-confidence | 26.1 pp / 22.7 pp |

Current model metrics:

| Metric | Value |
|---|---:|
| M1 MAE / R² / interval 80% | 13.9 min / 0.58 / 80.0% |
| M2 health AUC / AP | 0.934 / 0.650 |
| M2 school AUC / AP | 0.945 / 0.929 |

If the data changes, these numbers must be refreshed from the manifest/metrics
and the RAG process restarted.

---

## 9. `map_focus` contract

| Field | Source |
|---|---|
| `douar_codes` | `r1_villages.douar_code` |
| `commune_codes` | `r1_villages.commune_code` / `r1_communes.commune_code` |
| `facility_ids` | `facilities_tth.facility_id` |
| `site_ids` | `r2_sites.site_id` / `school_sites.site_id` |
| `bbox` | min/max of selected lon/lat, padded by 0.03° |

Coordinates are EPSG:4326 `[lon, lat]`. `bbox` is
`[west, south, east, north]`. IDs are strings.

---

## 10. Refresh and staleness

`knowledge.SCOPE`, model metrics, `KNOWLEDGE` texts and the entity index are
built at process import. After `make db-reload`:

```bash
# restart the RAG service
kill "$(cat /tmp/opencode/rag-api.pid)"
make rag-api RAG_PORT=8002
```

There is no refresh endpoint yet. A process that was not restarted can report
old counts or old text.

---

## 11. Data policy

- Raw HCP and `data_supp` files are internal and non-redistributable (`D-013`).
- The assistant refuses raw-row/Excel exports.
- It may return aggregates, project outputs, model cards and handoff metrics.
- Validation is **desk only**; no field validation is claimed.
