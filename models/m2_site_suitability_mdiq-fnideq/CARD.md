# M2 — Site suitability model (M'diq-Fnideq)

**Purpose.** Score candidate sites for a health centre. This is a **feasibility
prior**, not the final siting decision. The constrained optimizer selects.

**Labels.** 4 located health centres (positive) out of
13 in the province; 9 unlocated health centres are
excluded and never imputed. 52 feasible candidate
sites more than 2 km from any located health centre form the pseudo-absences.

**Features.** Terrain, road distance, population context, distance to the
nearest douar and commune centroid. Distance to the nearest existing health
centre is excluded (leakage).

**Validation.** StratifiedGroupKFold by commune (4 folds, capped by
the available commune groups and class counts). Random CV is shown only as a
contrast.

| CV | AUC | Average precision |
|---|---:|---:|
| Spatial (headline) | 0.375 | 0.091 |
| Random (contrast) | 0.938 | 0.809 |

**Limitations.** Existing facilities were not placed by an optimizer; the model
learns historical feasibility, not optimality. R2 excludes protected areas and
the JRC 100-year flood; forest, river proximity and the 500-year flood are
flags. Legal land/forest tenure is not modelled. The pseudo-absences are a
sample of feasible sites, not confirmed non-sites.
**Small-sample caveat.** Only 4 located health centres are available for M'diq-Fnideq; the spatial CV is unstable and should not be read as a reliable performance estimate. The scored sites remain a desk-screening prior only.



**Use.** Filter implausible sites and explain feasibility. The optimizer makes
the normative choice under budget and equity constraints.
