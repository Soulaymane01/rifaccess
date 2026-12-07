# Sensitivity analysis — R1 and R2

> **Scope:** Chefchaouen pilot sensitivity analysis. TTH-wide product numbers are in [canonical-numbers.md](canonical-numbers.md).

**Status:** rerun 2026-11-28 on the zero-fallback grid.
**Question:** does the headline survive plausible changes in the assumptions?
**Answer:** the **direction** of the result survives; the exact site coordinates do not.

All analysis is desk-based. Thresholds and costs are policy/engineering
assumptions, not measurements.

---

## 1. What was varied

R2 base case: **8 M MAD**, **60 min** winter health-centre time, **4 M MAD per
site [ASSUMPTION]**, vulnerability weight **0.5**, population-weighted demand on
the **580 located douars**, one site per commune, **474 eligible sites** after
protected-area/100-year-flood exclusions (**457 also new**). The 212 unlocated
douars are outside the matrix and outside every scenario.

One factor at a time, 14 scenarios × 3 objectives = 42 optimizer runs:

| Factor | Values |
|---|---|
| Threshold | 45 / **60** / 75 min |
| Budget | 6.4 / **8.0** / 9.6 M MAD (±20%) |
| Cost per site | 3.2 / **4.0** / 4.8 M MAD (±20%) |
| Vulnerability weight | 0.25 / **0.5** / 0.75 |
| Demand weighting | population / equal weight per douar |
| Season | winter / summer matrix |
| Demand confidence | all 580 located douars / high-confidence 454 only |
| Equity group | vulnerability ∩ EARI / vulnerability Q5 / EARI top 20% |

Script: `pipelines/12_sensitivity.py`.
Outputs: `output/tables/r2_sensitivity.csv`, `r2_sensitivity_summary.csv`.

---

## 2. What is stable

### 2.1 The equity trade-off always has the same direction

| Plan family | Total coverage | Equity group |
|---|---|---|
| Efficient | **highest** | lowest |
| Balanced | middle | middle |
| Equity-first | lowest | **highest** |

This ordering holds at 45, 60 and 75 min, at both budget levels, at both cost
levels, under equal douar weighting, and in summer. The magnitude changes; the
sign does not. Balanced can coincide with efficient when the 50% equity floor is
non-binding. The exception is the EARI-top-20% equity group, where the plans
nearly coincide because the group is defined by access.

At the base case (equity group = **vulnerability ∩ EARI**, 29 douars / 9,697
people):

| Plan | Gain | People reached | Equity group newly covered |
|---|---:|---:|---:|
| Efficient 8M/60 | **+3.49 pp** | 9,198 | 928 |
| Balanced 8M/60 | +3.49 pp | 9,198 | 928 |
| Equity-first 8M/60 | +1.88 pp | 4,969 | **1,462** |

### 2.2 60 minutes remains the binding threshold

| Threshold | People beyond | Share of located population |
|---|---:|---:|
| 45 min | 69,527 | 26.4% |
| **60 min** | **38,534** | **14.6%** |
| 75 min | 18,376 | 7.0% |
| 90 min | 7,087 | 2.7% |
| 120 min | 2,388 | 0.9% |

The exact number moves, but the policy conclusion does not: **the one-hour line
is where a new facility changes who is covered.** At 90–120 min the located
system is close to saturated.

### 2.3 The vulnerability weight does not change the equity portfolio

Vulnerability weights 0.5 and 0.75 produce **identical** selected sites and
identical coverage. At 0.25, the efficient plan changes to Mansoura + Oued Malha
(+3.56 pp / 9,386 people) but the balanced and equity-first plans are unchanged.
The equity result is therefore not an artefact of the 0.5 choice.

### 2.4 Equal douar weighting no longer changes the plan

When every douar counts equally instead of by population, all three plans are
**identical** to the base case at 8M/60. This is a change from the old
792-douar grid: once the synthetic points are removed, the efficient and equity
sites are already robust to the weighting choice.

### 2.5 High-confidence-only demand understates the need

If only the 454 high-confidence douars are used, the 60-min baseline rises from
85.39% to **87.22%**, but the filter removes **126 medium-confidence douars /
50,213 people** from the located demand and hides part of the gap.

| Plan (8M / 60min) | Gain | People reached | Vulnerable newly covered |
|---|---:|---:|---:|
| Efficient | +3.75 pp | 8,012 | 543 |
| Balanced | +3.75 pp | 8,012 | 543 |
| Equity-first | +1.86 pp | 3,983 | 1,077 |

The **equity-first site pair is unchanged** (Bni Smih, Bni Mansour; Jaccard 1.0);
the efficient/balanced pair moves to Mansoura + Bni Mansour (Jaccard 0.33). The
equity result is robust to confidence filtering; the scale of need and the
efficiency result are not. This is why **all-located demand remains primary**
and high-confidence-only is a sensitivity, not a replacement.

### 2.6 Equity-group sensitivity

The base case uses **vulnerability ∩ EARI**. Two alternatives:

| Equity group | 8M/60 efficient | balanced | equity-first | Reading |
|---|---:|---:|---:|---|
| Vulnerability ∩ EARI (base) | 928 | 928 | 1,462 | Trade-off preserved; 29-douar group |
| Vulnerability Q5 (old) | 1,782 | 1,782 | 2,082 | Same plan at 8M/60, but the group is mostly already covered (81.6%) |
| EARI top 20% | 5,453 | 5,453 | 7,556 | Nearly no trade-off; the group is defined by access |

The Q5 group is broader (116 douars / 43,737 people) and mostly already covered.
The intersection is the sharper claim: 29 douars instead of 116, and a 29.9%
baseline instead of 81.6%.

---

## 3. What is not stable

### 3.1 Exact site coordinates move with ±15 min

| Scenario | Efficient sites | Equity-first sites | Jaccard vs base |
|---|---|---|---|
| 60 min (base) | Mansoura, Bni Mansour | Bni Smih, Bni Mansour | 1.00 |
| 45 min | Bni Mansour, Mansoura | Bni Mansour, Mansoura | 0.00–0.33 |
| 75 min | Mansoura, Ouaouzgane | Bni Mansour, Tizgane | 0.00 |
| Summer | Bni Mansour, Ouaouzgane | Bni Mansour, Ouaouzgane | 0.00 |

**Implication for the pitch:** present the selected sites as **options under a
stated threshold**, not as “the” answer. The plan family and the trade-off are
the product; the coordinates are a scenario output.

### 3.2 The budget is lumpy at 4 M MAD per site

| Change | Sites affordable | Effect |
|---|---|---|
| Budget 6.4 M | 1 | Efficient site = Mansoura; gain +2.08 pp |
| Budget 8.0 M | 2 | Base |
| Budget 9.6 M | 2 | Same as base (2.4 sites affordable, 2 built) |
| Cost 3.2 M | 2 | Same portfolio as base |
| Cost 4.8 M | 1 | Same as the 6.4 M budget case |

A ±20% cost change flips the portfolio between one and two facilities. That is a
**discrete** sensitivity, not a smooth one, and it is honest to show it. It also
means the cost assumption is the single most consequential number in R2.

### 3.3 Summer improves access, so the gain is smaller

In summer the existing network already covers more people. The best plan adds
**+0.76 pp / 2,017 people**; all three objectives select the same pair at 8M/60.
The equity direction still holds, but the case for new construction is stronger
in winter — which is the planning season.

---

## 4. R1 threshold sensitivity

From `output/tables/desk_threshold_sensitivity.csv` (located population beyond
the health-centre threshold):

| Threshold | Population beyond | Share | Mean isolation score |
|---|---:|---:|---:|
| 45 min | 69,527 | 26.4% | 16.0 |
| **60 min** | **38,534** | **14.6%** | **13.7** |
| 75 min | 18,376 | 7.0% | 12.7 |
| 90 min | 7,087 | 2.7% | 12.2 |
| 120 min | 2,388 | 0.9% | 11.9 |

The high-confidence headline (22.7 pp gap) and the all-located figure (26.1 pp)
are reported separately in `desk-validation.md`; both are threshold-dependent
and neither is ground truth.

---

## 5. Verdict

| Claim | Robust? |
|---|---|
| 60 min is the binding threshold | **Yes** across 45–75 min |
| Equity-first buys equity-group coverage at the cost of total coverage | **Yes** in the base and Q5 variants; nearly not under EARI-only |
| Vulnerability weight 0.5 drives the result | **No** — 0.5 and 0.75 are identical; 0.25 changes only the efficient site |
| Equal douar weighting changes the answer | **No** — identical plans at 8M/60 |
| The exact sites are stable | **No** — they move with ±15 min and summer |
| The budget/cost result is smooth | **No** — it is lumpy at 4 M MAD per site |
| Summer is easier than winter | **Yes** — smaller gain, same direction |
| High-confidence-only demand changes the equity sites | **No** — same equity pair |
| High-confidence-only demand understates the need | **Yes** — removes 126 douars / 50,213 people |
| Unlocated douars are part of the optimisation | **No** — 212 douars / 85,688 people are outside the matrix |

**One-line version for the report:** *the trade-off is robust; the coordinates
are a scenario, not a certainty.*

---

## 6. Limits

- One-factor-at-a-time; interactions (e.g. threshold × cost) are not explored.
- Costs are assumptions; no staffing, equipment, recurrent costs or land.
- No capacity constraint: a facility covers all demand within the threshold.
- Protected areas and the JRC 100-year flood are excluded; forest, river
  proximity and the 500-year flood are flags. Legal land/forest tenure is not
  modelled.
- The matrix is validated against Stage 05, not field observations.
- 212 located-pilot douars have no coordinates and are outside the matrix; they
  are reported separately, not imputed.
- Desk validation only.

---

## 7. Files

| File | Content |
|---|---|
| `pipelines/12_sensitivity.py` | Sensitivity runner |
| `output/tables/r2_sensitivity.csv` | 42 runs with outcomes and base overlap |
| `output/tables/r2_sensitivity_summary.csv` | Pivot by scenario and objective |
| `output/tables/desk_threshold_sensitivity.csv` | R1 threshold sensitivity |
