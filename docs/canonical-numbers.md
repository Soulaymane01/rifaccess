# Canonical numbers — read this before writing a slide

_Last verified against the TTH and pilot manifests: 2026-12-08._

RifAccess has **two legitimate scopes**. Most documentation confusion comes from
mixing them. Use this page as the single source of truth.

| Scope | What it is | Where it is shown |
|---|---|---|
| **TTH product** | 8 provinces, 3,017 douars, 216 health + 216 school plans | Dashboard, API, PWA |
| **Chefchaouen pilot** | Methodological validation on 792 douars, 580 located, 27 plans | Final report, one-page brief, validation docs |

> **Rule:** label every slide with its scope. Do not mix a Chefchaouen number with
> a TTH number. In doubt, use the TTH product numbers for impact and the
> Chefchaouen pilot numbers only for methodological validation.

---

## 1. TTH product — 8 provinces

Source: `dashboard/public/data/layers/tth/manifest.json` and
`dashboard/public/data/layers/tth/r1_villages.csv` (computed values match the
dashboard).

| Indicator | Value |
|---|---:|
| Provinces | **8** |
| Douars | **3,017** total · **1,939** located · **1,078** without coordinates |
| Rural communes | **129** |
| Population | **1,382,463** total · **924,160** located · **458,303** without coordinates |
| Winter access gap (classic vs time) | **16.3 pp** all located · **14.7 pp** high-confidence |
| People beyond 60 min from a health centre, winter | **101,810** (11.0% of located population) |
| Children (HCP 7–12) beyond 30 min from a primary school | **30,235** (75.3% within 30 min) |
| Double disadvantage — health | **104 douars · 34,356 people** |
| Double disadvantage — school | **102 douars · 31,185 people · 5,231 children** |
| Precomputed plans | **216 health + 216 school** (27 per province) |
| M1 pooled model | MAE **13.8 min** · R² **0.57** · 80% interval coverage **80%** |

### TTH health scenarios — 8 M MAD / 60 min

Source: `dashboard/public/data/layers/tth/manifest.json` → `headline.r2_base_8m_60min`.

| Plan | Sites | Coverage gain | People reached | Equity group newly covered |
|---|---:|---:|---:|---:|
| Efficient | 8 | **+3.04 pp** | **28,087** | 1,662 |
| Balanced | 8 | +2.77 pp | 25,604 | 2,891 |
| Equity-first | 8 | +1.54 pp | 14,251 | **4,591** |

### TTH school scenarios — 4 M MAD / 30 min

Source: `dashboard/public/data/layers/tth/manifest.json` → `headline.school.base_4m_30min`.

| Plan | Sites | Coverage gain | Children reached | Equity children newly covered |
|---|---:|---:|---:|---:|
| Efficient | 15 | **+5.80 pp** | **3,709** | 215 |
| Balanced | 14 | +5.36 pp | 3,107 | 711 |
| Equity-first | 14 | +4.88 pp | 2,463 | **944** |

---

## 2. Chefchaouen pilot — methodological validation

Source: `output/handoff/manifest.json` and `output/handoff/r1_villages.csv`.

| Indicator | Value |
|---|---:|
| Douars | **792** total · **580** located · **212** without coordinates |
| Rural communes | **27** |
| Population | **349,519** total · **263,831** located · **85,688** without coordinates |
| Winter access gap | **22.7 pp** high-confidence · **26.1 pp** all located |
| People beyond 60 min from a health centre, winter | **38,534** |
| Children (HCP 7–12) beyond 30 min from a primary school | **13,383** (62.6% within 30 min) |
| Precomputed plans | **27 health + 27 school** |
| M1 pilot model | MAE **13.9 min** · R² **0.58** · 80% interval coverage **80%** |

### Pilot health scenarios — 8 M MAD / 60 min

Source: `output/handoff/manifest.json` → `headline.r2_base_8m_60min`.

| Plan | Sites | Coverage gain | People reached | Equity group newly covered |
|---|---:|---:|---:|---:|
| Efficient | 2 | **+3.49 pp** | **9,198** | 928 |
| Balanced | 2 | +3.49 pp | 9,198 | 928 |
| Equity-first | 2 | +1.88 pp | 4,969 | **1,462** |

### Pilot school scenarios — 4 M MAD / 30 min

Source: `output/handoff/manifest.json` → `headline.school.base_4m_30min`.

| Plan | Sites | Coverage gain | Children reached | Equity children newly covered |
|---|---:|---:|---:|---:|
| Efficient | 2 | **+3.04 pp** | **1,087** | 0 |
| Balanced | 2 | +2.11 pp | 756 | 217 |
| Equity-first | 2 | +0.86 pp | 307 | **298** |

---

## 3. The five mistakes to avoid

1. **Do not say “38,534 people” for TTH.** That is the Chefchaouen pilot. The
   TTH product number is **101,810**.
2. **Do not say “22.7 pp” for TTH.** That is the Chefchaouen high-confidence gap.
   The TTH gap is **16.3 pp** (all located) / **14.7 pp** (high confidence).
3. **Do not say “+3.49 pp / 9,198 people” for the TTH 8 M plan.** That is the
   pilot. The TTH 8 M/60 numbers are **+3.04 pp / 28,087 people** (efficient)
   and **+1.54 pp / 14,251 people** (equity-first).
4. **Do not mix “27 plans” and “216 plans”.** 27 is per province; TTH has
   **216 health + 216 school**.
5. **Do not show a site coordinate as a construction decision.** Sites are
   options under a stated budget, threshold and cost assumption.

---

## 4. How to refresh the numbers

```bash
# TTH product snapshot
python3 - <<'PY'
import json
m = json.load(open("dashboard/public/data/layers/tth/manifest.json"))
print(json.dumps(m["headline"], indent=2, ensure_ascii=False))
PY

# Pilot snapshot
python3 - <<'PY'
import json
m = json.load(open("output/handoff/manifest.json"))
print(json.dumps(m["headline"], indent=2, ensure_ascii=False))
PY
```

If a pipeline run changes these values, update this page **and** the root
README. Do not update only a slide.
