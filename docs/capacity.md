# Capacity — what can and cannot be modelled

> **Scope:** Chefchaouen pilot capacity diagnostic (relative pressure only; no beds/staff/classroom counts). TTH product context: [canonical-numbers.md](canonical-numbers.md).

**Status:** diagnostic added 2026-11-26.
**Inputs:** `health_facility_capacity_chefchaouen.csv`, `douars_access_chefchaouen.parquet`, `r2_sites.csv`.
**Script:** `pipelines/17_capacity_pressure.py`.

---

## 1. The data limit

No open file in `data/raw` publishes beds, staff, classrooms, teachers or
students:

| Field | Coverage |
|---|---:|
| Health `beds` / `staff` | **0 / 73** |
| School `classrooms` / `teachers` / `students` | **0 / 151** |

We therefore do **not** claim a capacity constraint. Instead, the pipeline
now produces an explicit **relative capacity-pressure diagnostic**.

---

## 2. Existing network pressure

Method:

1. Assign each douar to its nearest existing health facility.
2. Sum population per facility.
3. Divide by the Stage 05 relative supply weight (`DR 0.2`, other centres `0.5`,
   hospital `1.0`).

This is a **relative** measure, not beds or staff. Only facilities that are the
nearest facility for at least one located douar appear in the table (24 of the
73 capacity rows). The highest-pressure existing facilities are:

| Facility | Category | Assigned population | Supply weight | Demand / supply |
|---|---|---:|---:|---:|
| Targha | DR | 12,216 | 0.2 | **61,080** |
| Malha | CSR-1 | 30,127 | 0.5 | 60,254 |
| Bou Ahmed | CSR-1 | 22,802 | 0.5 | 45,604 |
| Tamorot | CSR-2 | 21,573 | 0.5 | 43,146 |
| Bab Berred | CSR-2 | 20,883 | 0.5 | 41,766 |

Full table: `output/tables/health_capacity_pressure.csv`.

---

## 3. Selected R2 sites

For each plan, currently-uncovered douars within the threshold are assigned to
their fastest selected site. Demand is divided by a **new-centre supply weight
of 0.5** (the existing Stage 05 "other centre" assumption).

- 54 selected-site rows (27 plans × 2–3 sites).
- **No selected site exceeds twice the existing median pressure.**
- The highest selected-site pressure is **0.53×** the existing median
  (`M2-0380`, Mansoura, balanced/efficient 8M/60).
- `overload_flag = 0` for every selected site.

Output: `output/tables/r2_capacity_pressure.csv`.
Summary: `output/tables/capacity_pressure_summary.json`.

**Reading:** the selected sites are not obviously oversized relative to the
existing network, but this is a **screening result**, not a staffing plan.

---

## 4. School capacity

The MENPS file has no classrooms, teachers or students. There is no defensible
school capacity proxy in the repo. School siting therefore remains a
**coverage/access** model, not a capacity model. Adding classrooms/teachers is a
data request, not a modelling tweak.

---

## 5. What would make this a real constraint

1. Facility-level beds and staff (health), classrooms and teachers (schools).
2. A maximum catchment population or service standard per facility type.
3. Recurrent-cost and staffing assumptions, reviewed by the directorates.
4. A capacity-aware assignment model (multi-allocation, not binary coverage).

Until then, the honest statement is: **access-constrained siting with a
capacity-pressure diagnostic, not capacity-constrained siting.**
