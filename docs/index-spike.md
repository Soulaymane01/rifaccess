# Isolation index spike — old R1 score vs EARI

**Status:** spike complete 2026-11-25; **adopted** for R1 display and R2 health equity (D-026).
**Updated:** 2026-11-28 — zero-fallback data revision; EARI is computed on the 580 located douars only.
**Pilot:** Chefchaouen, 792 douars (580 located, 212 unlocated), 349,519 people.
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
| Mean / median | 13.18 / 5.29 |
| P90 | 37.77 |
| Score ≥60 | 18 douars / 3,710 people |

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
| Mean / median | 18.19 / 7.99 |
| P90 | 50.15 |
| Top-20% threshold | 31.29 |

---

## 4. Comparison

| Check | Result |
|---|---:|
| Spearman, old vs EARI | **0.876** |
| Pearson | 0.965 |
| Top-20% overlap | **102 / 116** |
| Top-50 list overlap | **47 / 50** |
| Top-20 list overlap | 19 / 20 |
| Old score vs EARI access core | 14.98 max |

The broad geography is stable. Fourteen douars change top-20% membership; the
marginal changes are seasonal/capacity cases. The old score remains the
reference. The maximum recomputation difference is larger than before because
the old score uses the former Stage 05 school times while EARI uses the official
151-school access table; an exact match is not expected.

The 212 unlocated douars are not in this table: they have no access times, no
EARI and no ABI. They are counted in the handoff with blank fields.

---

## 5. Service bundle and Access Burden

| Services within threshold | Douars | Population |
|---|---:|---:|
| 0 / 5 | 54 | 20,709 |
| 1 / 5 | 49 | 14,873 |
| 2 / 5 | 54 | 24,636 |
| 3 / 5 | 86 | 33,734 |
| 4 / 5 | 73 | 31,456 |
| 5 / 5 | 264 | 138,423 |

**157 douars / 60,218 people reach at most 2 of 5 services.**

- Seasonal gap: median **8.2 min**, P90 **24.4 min**, max **115.1 min**;
  **5.5%** of located douars have a >30 min gap.
- ABI (school + health trips): **1.86M person-hours/year**, **7.1 per capita**;
  school trips are 97.5% of the total because of the 180-day assumption.

ABI is illustrative, not observed travel behaviour.

---

## 6. Equity — the main result

| Group | Douars | Population | 60-min baseline | Mean old | Mean EARI |
|---|---:|---:|---:|---:|---:|
| Vulnerability Q5 (old) | 116 | 43,737 | **81.6%** | 16.3 | 21.8 |
| EARI top 20% | 116 | 40,199 | **24.1%** | 41.6 | 54.9 |
| Vulnerability ∩ EARI | **29** | **9,697** | **29.9%** | 44.8 | 60.1 |

The old equity group is mostly already covered. EARI top 20% is the
opposite; the intersection is the sharpest double-disadvantaged group.

### R2 at 8M / 60 min

| Equity group | Efficient | Balanced | Equity-first |
|---|---:|---:|---:|
| Vulnerability Q5 | 1,782 group newly covered | 1,782 | 2,082 |
| EARI top 20% | 5,453 | 5,453 | 7,556 |
| Vulnerability ∩ EARI | 928 | 928 | 1,462 |

- **EARI top 20% alone removes most of the trade-off** because it is defined by
  access; the efficient plan already covers 5,453 of its people.
- **The intersection preserves the trade-off** but focuses it on 29 douars /
  9,697 people.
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
- 212 located-pilot douars have no coordinates and are excluded from EARI,
  ABI and the R2 equity comparison; their 85,688 people are reported separately.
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
| `output/tables/index_spike_douars.csv` | 580 located douars with all components |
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
