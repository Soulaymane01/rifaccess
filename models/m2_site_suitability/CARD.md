# M2 — Site suitability model (Chefchaouen)

**Purpose.** Score candidate sites for a health centre. This is a **feasibility
prior**, not the final siting decision. The constrained optimizer selects.

**Labels.** 65 existing health centres (positive) vs
320 feasible candidate sites more than 2 km from any
existing health centre (pseudo-absence).

**Features.** Terrain, road distance, population context, distance to the
nearest douar and commune centroid. Distance to the nearest existing health
centre is excluded (leakage).

**Validation.** StratifiedGroupKFold by commune (5 folds). Random CV is shown
only as a contrast.

| CV | AUC | Average precision |
|---|---:|---:|
| Spatial (headline) | 0.954 | 0.814 |
| Random (contrast) | 0.983 | 0.937 |

**Limitations.** Existing facilities were not placed by an optimizer; the model
learns historical feasibility, not optimality. R2 excludes protected areas and
the JRC 100-year flood; forest, river proximity and the 500-year flood are
flags. Legal land/forest tenure is not modelled. The pseudo-absences are a
sample of feasible sites, not confirmed non-sites.

**Use.** Filter implausible sites and explain feasibility. The optimizer makes
the normative choice under budget and equity constraints.
