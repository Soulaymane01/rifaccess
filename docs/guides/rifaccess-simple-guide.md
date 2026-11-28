# RifAccess — The Simple Guide

**One sentence:** RifAccess measures how far a village really is from a road, a school and a health service, then helps decide what to build or send first.

---

## The problem in one minute

A map can lie.

A village may be 2 km from a road on paper — but the road is a dirt track, the path climbs 500 metres, and in winter the track closes. The nearest health centre may be 1 hour 20 away, not 20 minutes. The nearest hospital may be a three-hour drive in good weather.

Classic indicators measure **distance**. RifAccess measures **time**: walking, then driving, in summer and in winter.

That changes the picture. Villages that looked connected turn out to be isolated. Investments that looked expensive turn out to reach more people. And the worst-off villages stop being invisible.

---

## The whole system, told through one village

Read it left to right:

**1 Gather → 2 Measure → 3 Diagnose → 4 Decide.**

Then, if needed, an **optional add-on**: a mobile convoy.

The colored cards are the four core steps. The convoy is not required for R1 or R2; it is an interim response for the villages that remain far after the investment.

<div class="landscape">
<img src="../visuals/rifaccess-village-story.png" alt="One village, end to end">
</div>

---

## Step 1 — Gather what we know

We use open data:

- **The national census (HCP):** 3,020 villages, 146 communes, population, age, housing.
- **OpenStreetMap:** roads, tracks and paths.
- **Satellite data:** slope, land cover, rivers, rainfall, snow.
- **Ministry lists:** schools and health facilities.
- **Field knowledge:** teachers, health workers, local associations.

**The missing piece:** the census village list has no coordinates. We locate each village using satellite-detected buildings, OpenStreetMap place names and desk checks. Every location gets a confidence level: **high**, **medium** or **unlocated**. We show unlocated villages separately instead of pretending every point is exact.

---

## Step 2 — Measure the real trip

We do not draw a straight line.

We build a map of **how slow the ground is**:

- steep ground is slower;
- forest and rough ground are slower;
- a river crossing costs time;
- snow and mud in winter cost more.

Then we compute the real trip:

1. **Walk** from the village to the nearest road.
2. **Drive** from that road to the school, health centre or hospital.

We do it for **summer** and **winter**.

A village that is 2 km from a road on paper can be **1 hour 20 from a health centre in winter**. That gap between the map and real life is the reason the project exists.

---

## Step 3 — Diagnose each village (R1)

For every village, the tool produces a one-page card:

- travel time to a road, a primary school, a collège, a health centre and a hospital;
- an **isolation score** from 0 to 100;
- a flag: isolated or not;
- the **reasons**: "60 min walk to the road", "no paved road within 4.2 km";
- the **needs**: mobile convoy now, health centre later.

**Example.** Douar X has 640 people. It is 60 minutes from a road, 110 minutes from a health centre, and 220 minutes from a hospital. Score: **72/100**. It is isolated. The reason is simple: the health centre and the hospital are too far.

**Why a score and reasons, not just true/false?** Because "isolated" alone does not tell you what to fix. A planner needs to know whether the answer is a road, a school, a clinic or a convoy.

---

## Step 4 — Choose the best investment (R2)

Now we look at all villages together.

- **M2** estimates where building is feasible: slope, flood risk, roads, land, protected areas.
- The **optimizer** chooses the best set of sites under a budget and an equity rule.
- The result is not one answer, but **three plans**:

| Plan | What it does |
|---|---|
| **Efficient** | Reaches the most people in total. |
| **Balanced** | Reaches many people and protects the worst-off. |
| **Equity-first** | Prioritizes the villages that are worst off. |

**Example.** With 8 million MAD, the balanced plan reaches **3,100 additional people** and cuts the worst-off gap by **18 points**.

**Why not "close to all villages equally"?** Because equal distance is impossible in mountains, and it is not the right goal. The goal is to cover as many people as possible **without leaving the worst-off behind**. The tool shows the trade-off instead of hiding it.

---

## Optional add-on — Act now (R3)

A new health centre takes years. Some villages cannot wait.

A **mobile convoy** can visit them every month. The tool proposes circuits: which villages, in what order, with what vehicle and staff.

This is an **add-on**, not a core step. The core system works without it: R1 + R2 + the dashboard. The convoy is for the villages that remain beyond the threshold after the investment.

It does **not** know who is sick today. It prioritizes by isolation, vulnerability and distance. It is a planning tool, not an emergency service. That honesty matters.

---

## A village, end to end

| Frame | What it says |
|---|---|
| **The village** | 640 people. 60 min walk to a road. 110 min to a health centre. 220 min to a hospital. |
| **The diagnosis** | Score 72/100. Isolated because health and hospital are too far. 31% of people are over 60. Needs a convoy now, a health centre later. |
| **The decision** | 8 million MAD. The balanced plan reaches 3,100 more people and cuts the worst-off gap by 18 points. |
| **The action (with the optional convoy)** | 900 people are still beyond 90 minutes. Monthly convoy. New health centre in 2027. Track upgrade under study. |

---

## What the planner sees

- A regional map of isolation.
- A card for each village, with reasons.
- A budget slider and three plans.
- A convoy circuit (only if the optional add-on is enabled).
- A one-page brief for the council.

---

## What the tool does not do

- It does **not** decide the budget. People do.
- It does **not** diagnose patients.
- It does **not** replace on-the-ground verification.
- It does **not** claim precision where the data is missing.
- It does **not** allocate money automatically.

---

## Why this is different

- **Real travel time**, not straight-line distance.
- **Summer and winter**, because a track can close.
- **Walking plus driving**, because the last kilometre matters.
- **Village-level**, not only commune-level.
- **Compares a road, a school, a clinic and a convoy** on the same budget.
- **Shows efficiency and equity together**, not one without the other.
- **Says what it does not know.**

---

## Why not one simple "2-hour rule"?

A hospital and a primary school are not the same service.

Two hours of walking in the Rif is roughly **4–6 km and 400–800 metres of climb**. Requiring every village to be within two hours' walk of a hospital would imply dozens of hospitals — not realistic.

So the tool uses **different thresholds for different services**:

- about **30 minutes** to a primary school;
- about **60 minutes** to a health centre;
- about **90–120 minutes by road** to a hospital;
- about **30 minutes** to an all-season road.

These are policy choices, not universal truths. The planner can change them and immediately see the cost.

The 2-hour rule can still be used as an **equity constraint** for primary care. That is a good use of it: "no village should be more than two hours from basic care." It is just not the right rule for every service.

---

## What we need to make it real

- **Desk validation** with HCP distances, confidence tiers and sensitivity analysis. Field visits are not possible in this hackathon.
- **Facility capacity data** from the Ministry (staff, beds, classrooms).
- **Land and construction costs** for candidate sites.
- **One pilot province** to prove the method.
- **A partner** at the regional health or education directorate.

---

## Mini glossary

| Word | Meaning |
|---|---|
| **Douar** | A village — the smallest rural unit in the census. |
| **Commune** | A group of villages; the local authority. |
| **R1** | The village diagnosis. |
| **R2** | The investment plan. |
| **R3** | The mobile service plan. |
| **M1** | The model that estimates access and need where data is missing. |
| **M2** | The model that checks where building is feasible. |
| **Optimizer** | The tool that chooses the best set of sites under a budget. |

---

## Go deeper

The full method, model cards, validation plan and open decisions are in **`../architecture/rifaccess-system-architecture.md`**.

**Visuals:** `../visuals/rifaccess-village-story.png` (this one), `../visuals/rifaccess-technical-map.png` (architecture and tools), `../visuals/rifaccess-geo-toolkit.png` (geo concepts and tools), `../visuals/rifaccess-plan.png` (four-week plan). All four are also in `../visuals/rifaccess-visual-pack.pdf`.
