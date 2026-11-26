# Capacity — what can and cannot be modelled

**Status:** diagnostic added 2026-11-26.
**Inputs:** `health_facility_capacity_chefchaouen.csv`, `douars_access_chefchaouen.parquet`, `r2_sites.csv`.
**Script:** `pipelines/17_capacity_pressure.py`.

---

## 1. The data limit

No open file in `data/raw` publishes beds, staff, classrooms, teachers or
students:

| Field | Coverage |
|---|---:|
| Health `beds` / `staff` | **0 / 72** |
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
nearest facility for at least one douar appear in the table (39 of the 72
capacity rows). The highest-pressure existing facilities are:

| Facility | Category | Assigned population | Supply weight | Demand / supply |
|---|---|---:|---:|---:|
| Medieq | DR | 16,923 | 0.2 | **84,615** |
| Bab Berred | CSR-2 | 22,962 | 0.5 | 45,924 |
| Tamorot | CSR-2 | 21,545 | 0.5 | 43,090 |
| Bni Mizar | DR | 8,408 | 0.2 | 42,040 |
| Bou Ahmed | CSR-1 | 18,925 | 0.5 | 37,850 |

Full table: `output/tables/health_capacity_pressure.csv`.

---

## 3. Selected R2 sites

For each plan, currently-uncovered douars within the threshold are assigned to
their fastest selected site. Demand is divided by a **new-centre supply weight
of 0.5** (the existing Stage 05 "other centre" assumption).

- 54 selected-site rows (27 plans × 2–3 sites).
- **No selected site exceeds twice the existing median pressure.**
- The highest selected-site pressure is **0.49×** the existing median
  (`M2-0389`, Mansoura, balanced/efficient 8M/60).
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
