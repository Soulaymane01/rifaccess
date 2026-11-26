# RifAccess — one-page brief

**For:** Direction régionale de la santé / regional planning team
**Pilot:** Chefchaouen province, Tanger-Tétouan-Al Hoceima
**Date:** 2026-11-24
**Status:** desk-validated prototype — not a field survey

---

## The finding

**Distance is not access.** In Chefchaouen, **90.6%** of the rural population
lives in a douar that “has” a health facility by the classic test. But only
**60.7%** can reach a health centre within **60 minutes in winter**.

That is a **29.9 pp Isolation Gap** across all 792 douars. On the
high-confidence village locations — the decision-grade subset — the gap is
**22.7 pp**. **52,980 people** are beyond one hour of care in winter.

---

## What we built

```
terrain + roads + facilities
        ↓
two-leg access engine (walk + drive, 3 seasons)
        ↓
R1 village diagnosis + M1 surrogate + confidence tiers
        ↓
M2 site suitability (523 feasible sites)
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
| **Efficient** | Mansoura, Ouaouzgane | **8,440** | 0 |
| **Balanced** | Mansoura, Tizgane | 6,192 | 985 |
| **Equity-first** | Tizgane, Bni Smih | 2,397 | **1,519** |

Equity group: **vulnerability ∩ EARI** — 38 douars / 13,295 people (24.04% covered at 60 min before investment). The old vulnerability quintile is a sensitivity, not the primary equity group.

The efficient plan maximises total coverage. The equity-first plan gives up
total coverage to reach the most vulnerable. **The tool makes that trade-off
explicit; it does not hide it in a single ranking.**

At 12 M MAD the best portfolio still leaves **43,272 people** beyond 60 min.
New buildings alone will not close the gap; upgrading existing facilities,
mobile services and transport must be part of the mix.

---

## School extension: 58.6% within 30 min

The same method extends to primary schools, using the same tier-agnostic
travel-time matrix, the official 151-school inventory and the HCP 7–12 cohort. **19,532 children** are beyond 30 min in winter.

At 4 M MAD / 30 min:

| Plan | Children reached | Equity children newly covered |
|---|---:|---:|
| Efficient | **1,235** | 0 |
| Balanced | 906 | 98 |
| Equity-first | 404 | **179** |

The school gap is comparable to the health gap at a stricter threshold, and
even 6 M MAD leaves 17,861 children beyond 30 min.

---

## What is robust

- **60 minutes is the binding policy line.** 90 and 120 min are near saturation.
- The **direction** of the trade-off holds under ±15 min thresholds, ±20%
  budget and cost, and alternative demand weights.
- The vulnerability weight (0.25–0.75) does not change the selected portfolio.
- Using only high-confidence demand raises the 60-min baseline to 89.98% but
  removes **135,901 people (39%)** and hides the most isolated villages. The
  equity-first site pair is unchanged; we keep all-demand as primary.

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
- Low-confidence village locations are a centroid fallback and are excluded
  from primary claims.
- No capacity, legal land/forest tenure or construction-cost detail; JRC flood and protected areas are applied, forest/river are proxies.
- The 4 M MAD cost is an assumption, and the portfolio is lumpy around it.
- The site×douar matrix is validated against the Stage 05 network, not against
  field observations.

**One line:** *the trade-off is robust; the coordinates are a scenario, not a
certainty.*

---

**Evidence:** `docs/final-report.md`, `docs/r2-scenarios.md`,
`docs/sensitivity.md`, `output/handoff/` (schema v1.5.0).
