# Sensitivity analysis — R1 and R2

**Status:** done 2026-11-24.
**Question:** does the headline survive plausible changes in the assumptions?
**Answer:** the **direction** of the result survives; the exact site coordinates do not.

All analysis is desk-based. Thresholds and costs are policy/engineering assumptions, not measurements.

---

## 1. What was varied

R2 base case: **8 M MAD**, **60 min** winter health-centre time, **4 M MAD per site [ASSUMPTION]**, vulnerability weight **0.5**, population-weighted demand on **all 792 douars**, one site per commune, **480 eligible sites** after protected-area/100-year-flood exclusions.

One factor at a time, 14 scenarios × 3 objectives = 42 optimizer runs:

| Factor | Values |
|---|---|
| Threshold | 45 / **60** / 75 min |
| Budget | 6.4 / **8.0** / 9.6 M MAD (±20%) |
| Cost per site | 3.2 / **4.0** / 4.8 M MAD (±20%) |
| Vulnerability weight | 0.25 / **0.5** / 0.75 |
| Demand weighting | population / equal weight per douar |
| Season | winter / summer matrix |
| Demand confidence | all 792 douars / high-confidence 454 only |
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

This ordering holds at 45, 60 and 75 min, at both budget levels, at both cost levels, under equal douar weighting, and in summer. The magnitude changes; the sign does not. Balanced can coincide with efficient when the 50% equity floor is non-binding. The exception is the EARI-top-20% equity group, where all three plans coincide because the group is defined by access.

At the base case (equity group = **vulnerability ∩ EARI**, 37 douars / 12,807 people):

| Plan | Gain | People reached | Equity group newly covered |
|---|---:|---:|---:|
| Efficient 8M/60 | **+2.41 pp** | 8,440 | 0 |
| Balanced 8M/60 | +1.77 pp | 6,192 | 985 |
| Equity-first 8M/60 | +0.69 pp | 2,397 | **1,519** |

### 2.2 60 minutes remains the binding threshold

| Threshold | People beyond | Share of population |
|---|---:|---:|
| 45 min | 84,896 | 24.3% |
| **60 min** | **52,980** | **15.2%** |
| 75 min | 34,106 | 9.8% |
| 90 min | 18,600 | 5.3% |
| 120 min | 5,832 | 1.7% |

The exact number moves, but the policy conclusion does not: **the one-hour line is where a new facility changes who is covered.** At 90–120 min the system is close to saturated.

### 2.3 The vulnerability weight does not change the portfolio

Vulnerability weights 0.25, 0.5 and 0.75 produce **identical** selected sites and identical coverage. The reason: the weight enters both the objective and the equity constraint multiplicatively, so the relative ranking is unchanged. The result is not an artefact of the 0.5 choice.

### 2.4 Equal douar weighting changes the efficient sites, not the equity result

When every douar counts equally instead of by population:

- Efficient and balanced sites move (small douars gain influence).
- **Equity-first selects exactly the same two sites** (Tizgane, Bni Smih) and covers the same 1,519 vulnerable people.
- Total gain falls from +2.41 to +1.54 pp because the objective is no longer population-weighted.

The equity result is therefore robust to the demand-weighting choice; the efficiency result is not.

### 2.5 High-confidence-only demand understates the need

If only the 454 high-confidence douars are used, the 60-min baseline rises from
84.84% to **89.98%**, and the gap falls from 52,980 to ~21,400 people — but the
filter removes **135,901 people (39%)** and 338 douars, including the most
isolated villages.

| Plan (8M / 60min) | Gain | People reached | Vulnerable newly covered |
|---|---:|---:|---:|
| Efficient | +2.96 pp | 6,331 | 534 |
| Balanced | +2.96 pp | 6,331 | 534 |
| Equity-first | +0.79 pp | 1,677 | 799 |

The **equity-first site pair is unchanged** (Tizgane, Bni Smih; Jaccard 1.0); the
efficient and balanced sites move (Jaccard 0.33). The equity result is robust to
confidence filtering; the scale of need and the efficiency result are not.
This is why **all-demand remains primary (D-015)** and high-confidence-only is a
sensitivity, not a replacement.

### 2.6 Equity-group sensitivity

The base case uses **vulnerability ∩ EARI**. Two alternatives:

| Equity group | 8M/60 efficient | balanced | equity-first | Reading |
|---|---:|---:|---:|---|
| Vulnerability ∩ EARI (base) | 0 | 985 | 1,519 | Trade-off preserved; 37-douar group |
| Vulnerability Q5 (old) | 0 | 985 | 1,519 | Same plan at 8M/60, but the group is mostly already covered (83.2%) |
| EARI top 20% | 6,544 | 6,544 | 6,544 | No trade-off; the group is defined by access |

The Q5 and intersection groups produce the same 8M/60 plan because the 985/1,519
newly covered people are in the intersection. The intersection is the sharper
claim: 37 douars instead of 159, and a 22.4% baseline instead of 83.2%.

---

## 3. What is not stable

### 3.1 Exact site coordinates move with ±15 min

| Scenario | Efficient sites | Equity-first sites | Jaccard vs base |
|---|---|---|---|
| 60 min (base) | Mansoura, Ouaouzgane | Tizgane, Bni Smih | 1.00 |
| 45 min | Bni Mansour, Mansoura | Mansoura, Tizgane | 0.00–0.33 |
| 75 min | Ouaouzgane, Talambote | Tassift, Tizgane | 0.00–0.33 |
| Summer | Ouaouzgane, Tassift | Ouaouzgane, Tassift | 0.00 |

**Implication for the pitch:** present the selected sites as **options under a stated threshold**, not as “the” answer. The plan family and the trade-off are the product; the coordinates are a scenario output.

### 3.2 The budget is lumpy at 4 M MAD per site

| Change | Sites affordable | Effect |
|---|---|---|
| Budget 6.4 M | 1 | Efficient site = Mansoura; gain +1.45 pp |
| Budget 8.0 M | 2 | Base |
| Budget 9.6 M | 2 | Same as base (2.4 sites affordable, 2 built) |
| Cost 3.2 M | 2 | Same portfolio as base |
| Cost 4.8 M | 1 | Same as the 6.4 M budget case |

A ±20% cost change flips the portfolio between one and two facilities. That is a **discrete** sensitivity, not a smooth one, and it is honest to show it. It also means the cost assumption is the single most consequential number in R2.

### 3.3 Summer improves access, so the gain is smaller

In summer the existing network already covers more people. The best plan adds **+0.77 pp / 2,678 people**; equity-first adds +0.47 pp / 1,642 (801 equity-group people). The equity direction still holds, but the case for new construction is stronger in winter — which is the planning season.

---

## 4. R1 threshold sensitivity

From `output/tables/desk_threshold_sensitivity.csv` (population beyond the health-centre threshold):

| Threshold | Population beyond | Share | Mean isolation score |
|---|---:|---:|---:|
| 45 min | 84,896 | 24.3% | 15.1 |
| **60 min** | **52,980** | **15.2%** | **13.2** |
| 75 min | 34,106 | 9.8% | 12.2 |
| 90 min | 18,600 | 5.3% | 11.7 |
| 120 min | 5,832 | 1.7% | 11.3 |

The high-confidence headline (22.7 pp gap) and the all-douar figure (29.9 pp) are reported separately in `desk-validation.md`; both are threshold-dependent and neither is ground truth.

---

## 5. Verdict

| Claim | Robust? |
|---|---|
| 60 min is the binding threshold | **Yes** across 45–75 min |
| Equity-first buys equity-group coverage at the cost of total coverage | **Yes** in the base and Q5 variants; not under EARI-only |
| Vulnerability weight 0.5 drives the result | **No** — 0.25–0.75 give identical portfolios |
| Equal douar weighting changes the equity answer | **No** — same equity sites |
| The exact sites are stable | **No** — they move with ±15 min |
| The budget/cost result is smooth | **No** — it is lumpy at 4 M MAD per site |
| Summer is easier than winter | **Yes** — smaller gain, same direction |
| High-confidence-only demand changes the equity sites | **No** — same equity pair |
| High-confidence-only demand understates the need | **Yes** — removes 135,901 people |

**One-line version for the report:** *the trade-off is robust; the coordinates are a scenario, not a certainty.*

---

## 6. Limits

- One-factor-at-a-time; interactions (e.g. threshold × cost) are not explored.
- Costs are assumptions; no staffing, equipment, recurrent costs or land.
- No capacity constraint: a facility covers all demand within the threshold.
- Protected areas and the JRC 100-year flood are excluded; forest, river
  proximity and the 500-year flood are flags. Legal land/forest tenure is not
  modelled.
- The matrix is validated against Stage 05, not field observations.
- Desk validation only.

---

## 7. Files

| File | Content |
|---|---|
| `pipelines/12_sensitivity.py` | Sensitivity runner |
| `output/tables/r2_sensitivity.csv` | 42 runs with outcomes and base overlap |
| `output/tables/r2_sensitivity_summary.csv` | Pivot by scenario and objective |
| `output/tables/desk_threshold_sensitivity.csv` | R1 threshold sensitivity |
