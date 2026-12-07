# RifAccess — Chefchaouen pilot one-page brief

**For:** Direction régionale de la santé / regional planning team
**Pilot:** Chefchaouen province, Tanger-Tétouan-Al Hoceima
**Date:** 2026-11-28
**Status:** desk-validated prototype — not a field survey

> **Scope:** this brief covers the **Chefchaouen pilot** (792 douars, 580 located,
> 27 plans). The TTH-wide 8-province product uses different numbers; see
> [canonical-numbers.md](canonical-numbers.md) and [../RUN_GUIDE.md](../RUN_GUIDE.md).

---

## The finding

**Distance is not access.** In Chefchaouen, **91.8%** of the located rural
population lives in a douar that “has” a health facility by the classic test.
But only **65.7%** can reach a health centre within **60 minutes in winter**.

That is a **26.1 pp Isolation Gap** across the 580 located douars. On the
high-confidence village locations — the decision-grade subset — the gap is
**22.7 pp**. **38,534 located people** are beyond one hour of care in winter.
The 212 unlocated douars (85,688 people) are reported separately; they are not
counted as covered or uncovered.

---

## What we built

```
terrain + roads + facilities
        ↓
two-leg access engine (walk + drive, 3 seasons)
        ↓
R1 village diagnosis + M1 surrogate + confidence tiers
        ↓
M2 site suitability (511 feasible sites)
        ↓
R2 budget-constrained optimizer (efficiency vs equity)
```

Everything is reproducible from scripts; every result is labelled
**desk-validated**.

---

## The choice at 8 M MAD

Cost assumption: **4 M MAD per health centre (capital only)**.

| Plan | Sites | People newly within 60 min | Equity group newly covered |
|---|---|---:|---:|
| **Efficient** | Mansoura, Bni Mansour | **9,198** | 928 |
| **Balanced** | Mansoura, Bni Mansour | 9,198 | 928 |
| **Equity-first** | Bni Smih, Bni Mansour | 4,969 | **1,462** |

Equity group: **vulnerability ∩ EARI** — 29 douars / 9,697 people (29.9% covered
at 60 min before investment). The old vulnerability quintile is a sensitivity,
not the primary equity group.

The efficient plan maximises total coverage. The equity-first plan gives up
total coverage to reach the most vulnerable. **The tool makes that trade-off
explicit; it does not hide it in a single ranking.**

At 12 M MAD the best portfolio still leaves **25,447 people** beyond 60 min.
New buildings alone will not close the gap; upgrading existing facilities,
mobile services and transport must be part of the mix.

---

## School extension: 62.6% within 30 min

The same method extends to primary schools, using the same tier-agnostic
travel-time matrix, the official 151-school inventory (142 located) and the
HCP 7–12 cohort in 580 located douars. **13,383 children** are beyond 30 min in
winter.

At 4 M MAD / 30 min:

| Plan | Children reached | Equity children newly covered |
|---|---:|---:|
| Efficient | **1,088** | 0 |
| Balanced | 756 | 217 |
| Equity-first | 307 | **298** |

The school gap is comparable to the health gap at a stricter threshold, and
even 6 M MAD leaves roughly 11,900 children beyond 30 min.

---

## What is robust

- **60 minutes is the binding policy line.** 90 and 120 min are near saturation.
- The **direction** of the trade-off holds under ±15 min thresholds, ±20%
  budget and cost, and alternative demand weights.
- The vulnerability weight (0.25–0.75) changes only the efficient site at 0.25;
  the equity portfolio is unchanged.
- Using only high-confidence demand raises the 60-min baseline to 87.22% but
  removes **126 medium-confidence douars / 50,213 located people** and hides
  part of the most isolated population. The equity-first site pair is unchanged;
  we keep all-located demand as primary.

**What is not robust:** the exact site coordinates. They move with the
threshold and with the lumpy 4 M MAD cost. Present them as **options under a
stated scenario**, not as a fixed answer.

---

## What we need next

1. **Capacity and staffing data** — the model currently assumes a facility
   covers all demand within the threshold.
2. **Legal land tenure and forest-domain layers** — before any site is
   treated as buildable. Flood (JRC 100-year) and protected areas are already
   applied; forest and river proximity are flags.
3. **A field check of the shortlisted sites** — the current validation is
   desk-based only.
4. **School capacity and teacher data** — the tier-agnostic matrix already
   covers primary schools; capacity is the missing layer. Collèges can reuse
   the same method next.

---

## Limits — stated up front

- No field visits or interviews; all validation is desk-based.
- 212 pilot douars (85,688 people) have no coordinates and are excluded from
  primary claims; they are counted with blank fields, never imputed.
- No capacity, legal land/forest tenure or construction-cost detail; JRC flood and protected areas are applied, forest/river are proxies.
- The 4 M MAD cost is an assumption, and the portfolio is lumpy around it.
- The site×douar matrix is validated against the Stage 05 network, not against
  field observations.

**One line:** *the trade-off is robust; the coordinates are a scenario, not a
certainty.*

---

**Evidence:** `docs/final-report.md`, `docs/r2-scenarios.md`,
`docs/sensitivity.md`, `output/handoff/` (schema v1.6.0).
