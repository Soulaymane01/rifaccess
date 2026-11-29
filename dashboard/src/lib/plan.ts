// Plan for any budget and threshold, with the rules of the team's CP-SAT solver (src/rifaccess/optimize.py, used by
// pipelines/11_optimize.py for health and 14_school_siting.py for schools), on the same Stage 05b matrix:
//   demand    = located douars beyond the threshold today (winter), weight = people × (1 + 0.5 × vulnerability)
//   coverage  = a candidate site covers a douar when its winter time ≤ threshold (data/site_reach.json)
//   sites     = same cost per site → budget ⇒ number of sites; at most ONE site per commune (max_per_group = 1)
//   efficace       : maximise the covered weight
//   équité d'abord : maximise the covered weight of the double-disadvantage group, then the total
//   équilibré      : maximise the covered weight, with at least half of the equity-first plan's covered equity weight
// Solved here by greedy + 1-swap + 2-swap local search. Checked against the 54 plans of the team (27 health,
// 27 schools): same optimum on the solver objective for every plan. For the team's own grid, the dashboard shows the
// team's plan itself.
import { CONFIG, type Objective, type ScenType } from "./config";
import type { DataBundle } from "./types";

export interface PlanProblem { k: number; thr: number; type: ScenType; nNeed: number; needPeople: number; nSites: number }

export function solveTeamRules(data: DataBundle, type: ScenType, k: number, thr: number, objective: Objective): { ids: string[]; info: PlanProblem } {
  const cfg = CONFIG.scenarios[type];
  const tf = type === "health" ? "time_health_winter_min" : "time_primary_school_winter_min";
  // Demand: located douars beyond the threshold (the team excludes douars without a computed time).
  const idx = new Map<string, number>();
  const w: number[] = [], eq: boolean[] = [], ppl: number[] = [];
  const vulns = data.villages.map((v) => v.vulnerability_pct as number | null).filter((x): x is number => x != null).sort((a, b) => a - b);
  const vMed = vulns.length ? vulns[Math.floor(vulns.length / 2)] : 0.5;
  for (const v of data.villages) {
    const before = (v[tf] as number | null) ?? null;
    if (before == null || before <= thr) continue;
    const p = type === "health" ? v.population || 0 : ((v.primary_age_population as number | null) ?? 0);
    const vul = (v.vulnerability_pct as number | null) ?? vMed;          // 0–1 in the team's data
    idx.set(v.douar_code, w.length);
    w.push(p * (1 + 0.5 * vul)); ppl.push(p);
    eq.push((type === "health" ? v.equity_intersection : v.school_equity_intersection) === 1);
  }
  const n = w.length;
  // Coverage of each candidate site within the threshold, and its commune.
  const sites: Array<{ id: string; commune: string; cov: number[] }> = [];
  for (const c of data.candidates) {
    if (c[cfg.candidateKey] !== 1) continue;
    const cov: number[] = [];
    for (const [code, t] of data.reach?.get(c.site_id) || []) { const i = idx.get(code); if (i != null && t <= thr) cov.push(i); }
    if (cov.length) sites.push({ id: c.site_id, commune: String(c.commune_code), cov });
  }
  const info: PlanProblem = { k, thr, type, nNeed: n, needPeople: ppl.reduce((a, b) => a + b, 0), nSites: sites.length };
  if (!n || !sites.length || k < 1) return { ids: [], info };

  const mark = new Uint8Array(n);
  // Value of a set of sites: [covered equity weight, covered total weight].
  const val = (set: number[]): [number, number] => {
    mark.fill(0);
    let tw = 0, ew = 0;
    for (const s of set) for (const i of sites[s].cov) if (!mark[i]) { mark[i] = 1; tw += w[i]; if (eq[i]) ew += w[i]; }
    return [ew, tw];
  };
  type Score = (v: [number, number]) => number[];
  const better = (a: number[], b: number[]) => { for (let i = 0; i < a.length; i++) { if (a[i] > b[i] + 1e-6) return true; if (a[i] < b[i] - 1e-6) return false; } return false; };

  const run = (score: Score): number[] => {
    // Greedy, one site per commune.
    let picked: number[] = [];
    for (let step = 0; step < k; step++) {
      const used = new Set(picked.map((s) => sites[s].commune));
      const base = score(val(picked));
      let best = -1, bs = base;
      for (let s = 0; s < sites.length; s++) {
        if (picked.includes(s) || used.has(sites[s].commune)) continue;
        const sc = score(val([...picked, s]));
        if (better(sc, bs)) { bs = sc; best = s; }
      }
      if (best < 0) break;
      picked.push(best);
    }
    // 1-swap, then 2-swap among the strongest candidates, until no improvement.
    const strongest = sites.map((_, s) => s).sort((a, b) => (score(val([b]))[0] - score(val([a]))[0]) || (score(val([b]))[1] ?? 0) - (score(val([a]))[1] ?? 0)).slice(0, 60);
    let cur = score(val(picked));
    for (let improved = true; improved;) {
      improved = false;
      for (let a = 0; a < picked.length && !improved; a++) {
        const rest = picked.filter((_, j) => j !== a), used = new Set(rest.map((s) => sites[s].commune));
        for (let s = 0; s < sites.length; s++) {
          if (picked.includes(s) || used.has(sites[s].commune)) continue;
          const sc = score(val([...rest, s]));
          if (better(sc, cur)) { picked = [...rest, s]; cur = sc; improved = true; break; }
        }
      }
      for (let a = 0; a < picked.length && !improved; a++) {
        for (let b = a + 1; b < picked.length && !improved; b++) {
          const rest = picked.filter((_, j) => j !== a && j !== b), used = new Set(rest.map((s) => sites[s].commune));
          for (let x = 0; x < strongest.length && !improved; x++) {
            const sx = strongest[x]; if (picked.includes(sx) || used.has(sites[sx].commune)) continue;
            for (let y = x + 1; y < strongest.length; y++) {
              const sy = strongest[y]; if (picked.includes(sy) || used.has(sites[sy].commune) || sites[sy].commune === sites[sx].commune) continue;
              const sc = score(val([...rest, sx, sy]));
              if (better(sc, cur)) { picked = [...rest, sx, sy]; cur = sc; improved = true; break; }
            }
          }
        }
      }
    }
    return picked;
  };

  const effScore: Score = (v) => [v[1]];
  const eqScore: Score = (v) => [v[0], v[1]];
  let picked: number[];
  if (objective === "efficient") picked = run(effScore);
  else {
    const eqPlan = run(eqScore);
    if (objective === "equity_first") picked = eqPlan;
    else {
      const floor = 0.5 * val(eqPlan)[0];
      picked = run((v) => [v[0] >= floor - 1e-6 ? 1 : 0, v[1]]);
    }
  }
  return { ids: picked.map((s) => sites[s].id), info };
}

// ---------------------------------------------------------------------------------------------------------------
// Best sites for one commune (Fiche décideur). For every candidate site of the team (eligible and new) and every
// threshold from the team's smallest one (60 min health, 15 min school) to 120 min (matrix limit), the commune's located douars it would bring under the threshold
// (beyond it today, within it from the site). Each site keeps the threshold where it links the most douars (then the
// most people; the smallest such threshold), and the sites are ranked the same way. Budget = one site.
// ---------------------------------------------------------------------------------------------------------------
export interface CommuneLink { code: string; people: number; before: number; after: number; vul: boolean }
export interface CommuneSite { id: string; commune: string; communeCode: string; thr: number; links: CommuneLink[]; people: number; vul: number; cost: number }

export function bestSitesForCommune(data: DataBundle, codes: Set<string>, type: ScenType, top = 3): CommuneSite[] {
  const cfg = CONFIG.scenarios[type];
  const ref = Math.min(...cfg.thresholds);                            // 60 min (health) / 15 min (school): the team's grid
  const tf = type === "health" ? "time_health_winter_min" : "time_primary_school_winter_min";
  const need = new Map<string, { before: number; people: number; vul: boolean }>();
  for (const v of data.villages) {
    if (!codes.has(v.douar_code)) continue;
    const before = (v[tf] as number | null) ?? null;
    if (before == null) continue;                                     // located douars only, as the team
    const people = type === "health" ? v.population || 0 : ((v.primary_age_population as number | null) ?? 0);
    need.set(v.douar_code, { before, people, vul: (type === "health" ? v.equity_intersection : v.school_equity_intersection) === 1 });
  }
  const out: CommuneSite[] = [];
  for (const c of data.candidates) {
    if (c[cfg.candidateKey] !== 1) continue;
    const hits: CommuneLink[] = [];
    for (const [code, t] of data.reach?.get(c.site_id) || []) {
      const n = need.get(code);
      if (n && t < n.before) hits.push({ code, people: n.people, before: n.before, after: t, vul: n.vul });
    }
    if (!hits.length) continue;
    let best: { thr: number; links: CommuneLink[]; people: number } | null = null;
    for (let T = ref; T <= 120; T += 5) {
      const g = hits.filter((h) => h.before > T && h.after <= T);
      if (!g.length) continue;
      const p = g.reduce((a, h) => a + h.people, 0);
      if (!best || g.length > best.links.length || (g.length === best.links.length && p > best.people + 1e-9)) best = { thr: T, links: g, people: p };
    }
    if (!best) continue;
    out.push({
      id: c.site_id, commune: c.commune_name_fr, communeCode: String(c.commune_code), thr: best.thr,
      links: [...best.links].sort((a, b) => b.people - a.people), people: best.people,
      vul: best.links.filter((h) => h.vul).reduce((a, h) => a + h.people, 0), cost: cfg.costMad,
    });
  }
  return out.sort((a, b) => b.links.length - a.links.length || b.people - a.people || a.thr - b.thr).slice(0, top);
}

// ---------------------------------------------------------------------------------------------------------------
// Scenario for one commune (Fiche décideur): sites added one by one (greedy, up to 3) so that the most douars of the
// commune pass under the threshold. Threshold: from the team's reference (60 min health, 15 min school) to 120 min, the
// one where the recommended option brings the most people. Budget = sites × cost per site.
// ---------------------------------------------------------------------------------------------------------------
export interface CommuneStep { k: number; ids: string[]; communes: string[]; douars: number; people: number; vul: number; codes: string[] }
export interface CommuneScenario { thr: number; type: ScenType; cost: number; need: number; needPeople: number; steps: CommuneStep[]; rec: number; refPeople?: number }

export function communeScenario(data: DataBundle, codes: Set<string>, type: ScenType, maxSites = 3): CommuneScenario | null {
  const cfg = CONFIG.scenarios[type];
  const ref = Math.min(...cfg.thresholds);
  const tf = type === "health" ? "time_health_winter_min" : "time_primary_school_winter_min";
  const dem = new Map<string, { before: number; people: number; vul: boolean }>();
  for (const v of data.villages) {
    if (!codes.has(v.douar_code)) continue;
    const before = (v[tf] as number | null) ?? null;
    if (before == null) continue;
    dem.set(v.douar_code, { before, people: type === "health" ? v.population || 0 : ((v.primary_age_population as number | null) ?? 0),
      vul: (type === "health" ? v.equity_intersection : v.school_equity_intersection) === 1 });
  }
  const reach: Array<{ id: string; commune: string; hits: Array<[string, number]> }> = [];
  for (const c of data.candidates) {
    if (c[cfg.candidateKey] !== 1) continue;
    const hits = (data.reach?.get(c.site_id) || []).filter(([code]) => dem.has(code));
    if (hits.length) reach.push({ id: c.site_id, commune: c.commune_name_fr, hits });
  }
  const solve = (T: number): CommuneScenario => {
    const need = [...dem].filter(([, d]) => d.before > T);
    const cov = reach.map((s) => ({ ...s, set: new Set(s.hits.filter(([code, t]) => t <= T && (dem.get(code)!.before > T)).map(([code]) => code)) })).filter((s) => s.set.size);
    const got = new Set<string>(), steps: CommuneStep[] = [], picked: typeof cov = [];
    for (let k = 1; k <= maxSites; k++) {
      let best: (typeof cov)[number] | null = null, bn = 0, bp = 0;
      for (const s of cov) {
        if (picked.includes(s)) continue;
        let n = 0, p = 0;
        for (const code of s.set) if (!got.has(code)) { n++; p += dem.get(code)!.people; }
        if (n > bn || (n === bn && p > bp)) { best = s; bn = n; bp = p; }
      }
      if (!best || bn === 0) break;
      picked.push(best); for (const code of best.set) got.add(code);
      const list = [...got];
      steps.push({ k, ids: picked.map((s) => s.id), communes: picked.map((s) => s.commune), douars: list.length,
        people: list.reduce((a, c) => a + dem.get(c)!.people, 0), vul: list.reduce((a, c) => a + (dem.get(c)!.vul ? dem.get(c)!.people : 0), 0), codes: list });
    }
    // Recommended: the last site that still adds at least 10 % of the commune's people beyond the threshold.
    const needPeople = need.reduce((a, [, d]) => a + d.people, 0);
    let rec = steps.length ? 1 : 0;
    for (let i = 1; i < steps.length; i++) if (steps[i].people - steps[i - 1].people >= 0.1 * needPeople) rec = i + 1;
    return { thr: T, type, cost: cfg.costMad, need: need.length, needPeople, steps, rec };
  };
  // Threshold: the one where the recommended option brings the most people (ties: the smaller threshold), from the
  // team's reference up to 120 min. The reference result is kept for the note.
  const atRef = solve(ref);
  let out = atRef;
  const val = (x: CommuneScenario) => (x.rec ? x.steps[x.rec - 1].people : 0);
  for (let T = ref + 5; T <= 120; T += 5) { const o = solve(T); if (val(o) > val(out)) out = o; }
  out.refPeople = val(atRef);
  return out.need || out.steps.length || atRef.need ? (out.need || out.steps.length ? out : atRef) : null;
}
