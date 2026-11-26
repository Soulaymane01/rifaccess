# School siting — primary schools (Chefchaouen)

**Purpose.** Extend the R2 method from health centres to primary schools.
The Stage 05b site×douar matrix is **tier-agnostic**, so it is reused directly.

**Demand.** HCP **7–12 population** by commune, allocated to douars by their
under-15 share (the census 7–12 cohort corresponds to ages 6–11). Commune
totals are exact HCP figures. Total: **47,210 children**.

**Inventory.** 151 official MENPS primary schools.

**Candidate sites.** 435 eligible sites at least 1 km from an official
primary school (of 523 total, after protected-area/flood constraints).
The M2 score is descriptive, not a gate.

**Model.** Presence model: 151 existing schools vs
320 pseudo-absences >2 km away. Spatial CV by
commune (5 folds): **AUC 0.951 / AP 0.934**.

**Baseline.** At **30 min** winter, **58.6%**
of children are covered; **19,532** are beyond.

**School EARI.** Primary access deficit + 0.20 × seasonal penalty, amplified
by primary-age need. Equity group: high primary-age need ∩ high school EARI.

**Scenarios.** 2/4/6 M MAD × 15/30/45 min × efficient/balanced/equity-first;
**2 M MAD per school [ASSUMPTION]**; one school per commune; demand confidence
**all 792 douars** (`demand_confidence = all`); `--confidence high` is a
sensitivity. **Balanced** is
the midpoint of the equity coverage achieved by the efficient and equity-first
portfolios (a fixed 50% floor is non-binding for schools).

**External check.** Routed time vs HCP self-reported distance is weak
(Spearman **0.081**); school access is not externally validated.

**Limits.** No classroom capacity, teachers or students in the MENPS file;
protected area and 100-year JRC flood are excluded, while forest/river/500-year
flood are flags. Demand uses the HCP 7–12 cohort; allocation to douars is by under-15 share. Official school
coordinates: 132 high / 8 medium / 11 low confidence. Desk validation only; no
field visits. Selected sites are options under a scenario.

**Files.**
`output/tables/school_plans.csv`, `school_sites.csv`,
`output/maps/school_siting.png`, `docs/school-siting.md`.
