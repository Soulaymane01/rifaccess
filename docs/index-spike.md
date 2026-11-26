# Isolation index spike — old R1 score vs EARI

**Status:** spike complete 2026-11-25; **adopted** for R1 display and R2 health equity (D-026).
**Updated:** 2026-11-26 — the official 151-school access table is attached before EARI/ABI.
**Pilot:** Chefchaouen, 792 douars, 349,519 people.
**Visual report:** `../datathon-docs/index-comparison-report.html` (pre-official-school correction; this page is current).

---

## 1. Why

The current R1 isolation score is a time-based measure (five service deficits +
vulnerability). It is a strong baseline, but it does not price:

- **seasonality** — winter can be much worse than summer;
- **capacity** — a nearby but overcrowded facility is not accessible;
- **breadth** — a village can be 0/5 services, not only far from one.

Another team is adding household electricity and water to its index. We
deliberately do **not** do that. Electricity and water are amenities and
development outcomes, not access. Mixing them into the access score makes it
harder to interpret and rewards the wrong intervention. They remain a separate
development profile and, where facility-level, a capacity modifier.

**Positioning:** *they measure what a village has; we measure what it costs to
reach what it needs.*

---

## 2. Old index

```
d(i,s) = clip((T(i,s) - τ(s)) / τ(s), 0, 1)
Old(i) = 100 * (Σ_s w(s)·d(i,s)) * (1 + β·v(i)) / (1 + β)
```

Five services: road 30 · primary 30 · collège 60 · health 60 · hospital 120 min.
Weights 0.15 / 0.15 / 0.15 / 0.30 / 0.25; β = 0.5.

| Statistic | Value |
|---|---:|
| Mean / median | 13.2 / 4.3 |
| P90 | 40.9 |
| Score ≥60 | 39 douars / 11,145 people |

---

## 3. New index — EARI

```
access_core(i) = clip(access_deficit + 0.20·seasonal_penalty + 0.10·capacity_gap, 0, 1)
EARI(i)        = 100 * access_core(i) * (1 + 0.5·v(i)) / (1 + 0.5)
```

- **Access deficit** is the base (same five services).
- **Seasonal penalty** = health winter − summer gap / 60.
- **Capacity gap** = relative percentile of E2SFCA winter health access.
- **Need** is an amplifier, not an additive component. A village with zero
  access deficit stays at zero, even if it is vulnerable.

Service bundle (0–5) and Access Burden (ABI) are companion metrics, not
composite components. The bundle overlaps heavily with the access deficit;
including both would double-count.

| Statistic | EARI |
|---|---:|
| Mean / median | 19.3 / 8.6 |
| P90 | 56.3 |
| Top-20% threshold | 33.6 |

---

## 4. Comparison

| Check | Result |
|---|---:|
| Spearman, old vs EARI | **0.927** |
| Pearson | 0.982 |
| Top-20% overlap | **152 / 159** |
| Top-50 list overlap | **48 / 50** |
| Top-20 list overlap | 11 / 20 |
| Old score vs EARI access core | 13.55 max |

The broad geography is stable. Seven douars enter and seven leave the top 20%;
the marginal changes are seasonal/capacity cases. Examples: Fifi and Bni Bouzra
enter; Ouaouzgane and Laghdir leave. The old score remains the reference; the
official-school correction changes the access inputs, so an exact recomputation
of the old score is not expected.

---

## 5. Service bundle and Access Burden

| Services within threshold | Douars | Population |
|---|---:|---:|
| 0 / 5 | 91 | 32,673 |
| 1 / 5 | 57 | 22,959 |
| 2 / 5 | 52 | 23,055 |
| 3 / 5 | 126 | 53,616 |
| 4 / 5 | 142 | 52,954 |
| 5 / 5 | 324 | 164,262 |

**200 douars / 78,687 people reach at most 2 of 5 services.**

- Seasonal gap: median **8.1 min**, P90 **27.6 min**, max **171.8 min**;
  **8.2%** of douars have a >30 min gap.
- ABI (school + health trips): **3.65M person-hours/year**, **10.5 per capita**;
  school trips are 97.1% of the total because of the 180-day assumption.

ABI is illustrative, not observed travel behaviour.

---

## 6. Equity — the main result

| Group | Douars | Population | 60-min baseline | Mean old | Mean EARI |
|---|---:|---:|---:|---:|---:|
| Vulnerability Q5 (old) | 159 | 65,133 | **83.2%** | 14.0 | 21.8 |
| EARI top 20% | 159 | 58,192 | **16.8%** | 45.3 | 58.4 |
| Vulnerability ∩ EARI | **38** | **13,295** | **24.0%** | 42.4 | 58.7 |

The old equity group is mostly already covered. EARI top 20% is the
opposite; the intersection is the sharpest double-disadvantaged group.

### R2 at 8M / 60 min

| Equity group | Efficient | Balanced | Equity-first |
|---|---:|---:|---:|
| Vulnerability Q5 | 0 group newly covered | 985 | 1,519 |
| EARI top 20% | 6,198 | 6,198 | 6,198 |
| Vulnerability ∩ EARI | 0 | 985 | 1,519 |

- **EARI top 20% alone removes the trade-off** because it is defined by access;
  the efficient plan already covers it.
- **The intersection preserves the trade-off** but focuses it on 38 douars /
  13,295 people.
- The plan itself does not change at 8M/60; the **equity claim** becomes much
  sharper.

**Adopted:** EARI is the R1 priority/display index; the old score remains the
reference. The R2 health equity group is **vulnerability ∩ EARI**. EARI top 20%
is a place-based ranking, not the sole equity constraint.

---

## 7. Caveats

- Desk-validated only; no field visits.
- Capacity gap is a relative percentile of E2SFCA with type-based supply proxies.
- Seasonal penalty uses health only; other services may differ.
- ABI uses frequency assumptions and the HCP 7–12 cohort for primary-school
  trips; it is an illustration, not a measurement.
- EARI/ABI use the official 151-school access table; this is why the old score
  and the EARI access core do not recompute to the same value.
- Any composite has weight choices; EARI is shown with its components.
- EARI is adopted as the R1 display/priority index; the old score remains the
  reference. The spike is the evaluation evidence, not the production code path.

---

## 8. Files

| File | Content |
|---|---|
| `src/rifaccess/index.py` | Production EARI + Access Burden implementation |
| `pipelines/15_index_spike.py` | EARI comparison + equity/R2 evaluation |
| `scripts/make_index_report.py` | Visual HTML report generator |
| `output/tables/index_spike_douars.csv` | 792 douars with all components |
| `output/tables/index_spike_summary.json` | Key statistics |
| `output/tables/index_top20_changes.csv` | Top-20% entrants/leavers |
| `output/tables/index_equity_groups.csv` | Equity-group comparison |
| `output/tables/index_r2_equity_comparison.csv` | R2 8M/60 under three groups |
| `output/maps/index_old.png` | Old score map |
| `output/maps/index_eari.png` | EARI map |
| `output/maps/index_difference.png` | Percentile rank change |
| `output/maps/index_service_bundle.png` | 0–5 service bundle |
| `output/maps/index_equity_groups.png` | Equity group alternatives |
| `../datathon-docs/index-comparison-report.html` | Visual report |

Reproduce:

```bash
.venv/bin/python pipelines/15_index_spike.py
.venv/bin/python scripts/make_index_report.py
```
