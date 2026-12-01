# M2 — Site suitability model (Tanger-Assilah)

**Purpose.** Score candidate sites for a health centre. This is a **feasibility
prior**, not the final siting decision. The constrained optimizer selects.

**Labels.** 36 located health centres (positive) out of
42 in the province; 6 unlocated health centres are
excluded and never imputed. 320 feasible candidate
sites more than 2 km from any located health centre form the pseudo-absences.

**Features.** Terrain, road distance, population context, distance to the
nearest douar and commune centroid. Distance to the nearest existing health
centre is excluded (leakage).

**Validation.** StratifiedGroupKFold by commune (5 folds, capped by
the available commune groups and class counts). Random CV is shown only as a
contrast.

| CV | AUC | Average precision |
|---|---:|---:|
| Spatial (headline) | 0.999 | 0.989 |
| Random (contrast) | 1.000 | 0.998 |

**Limitations.** Existing facilities were not placed by an optimizer; the model
learns historical feasibility, not optimality. R2 excludes protected areas and
the JRC 100-year flood; forest, river proximity and the 500-year flood are
flags. Legal land/forest tenure is not modelled. The pseudo-absences are a
sample of feasible sites, not confirmed non-sites.


**Use.** Filter implausible sites and explain feasibility. The optimizer makes
the normative choice under budget and equity constraints.
