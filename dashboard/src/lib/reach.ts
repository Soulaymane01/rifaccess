// Investment Lab — the single calculation of a plan's effect, used by every panel and by the map.
//
// It is the calculation of pipelines/11_optimize.py (health) and pipelines/14_school_siting.py (schools),
// on the team's Stage 05b site → douar matrix (winter), exported to data/site_reach.json:
//   before  = the douar's winter time to the nearest existing facility today (handoff r1_villages)
//   after   = min(before, best winter time from a selected site)
//   reached = people (or 7-12 year olds) of the douars beyond the threshold before and within it after
//   vulnerable newly covered = the same, for the equity group (vulnerability ∩ EARI; schools: many children ∩ school EARI)
// Checked against every plan of the handoff (27 health, 27 school): people reached, vulnerable newly covered,
// coverage %, vulnerable coverage % and mean time are reproduced (mean time to 0.001 min, the matrix is
// exported at 0.1 min). The only difference: the pipeline truncates vulnerable children to an integer (80.8 → 80).
import { CONFIG, type ScenType } from "./config";
import type { DataBundle, Site, Village } from "./types";

export type GainStatus = "gain" | "out" | "in";
export interface GainRow {
  code: string; lon: number; lat: number; st: GainStatus;
  before: number | null; after: number | null;   // winter minutes, today and with the plan's sites
  site: string | null;                            // selected site that serves the douar best after the plan
  people: number; vul: boolean;
  prio: boolean;                                  // priority douar: top 20 % of the access index (EARI, or school EARI)
}
export interface SiteShare {
  people: number; douars: number; vul: number;    // douars that gain access and that this site serves best
  unique: number;                                 // people no other selected site brings under the threshold
}
export interface GainResult {
  type: ScenType; thr: number;
  ids: string[];                                  // evaluated sites
  complete: boolean;                              // false when a site is missing from the matrix export
  rows: GainRow[];                                // douars with coordinates (map)
  gainRows: GainRow[]; gainPeople: number; gainVul: number;
  total: number;                                  // demand: population (health) or 7-12 year olds (schools)
  covBefore: number; covAfter: number;            // % of the demand within the threshold
  uncBefore: number; uncAfter: number;            // demand beyond the threshold
  vulBefore: number; vulAfter: number;            // % of the equity group within the threshold
  meanBefore: number; meanAfter: number;          // demand-weighted mean winter time (min)
  prioLeft: number; prioLeftPeople: number;       // priority douars still beyond the threshold after the plan
  perSite: Map<string, SiteShare>;
}

const timeField = (type: ScenType) => (type === "health" ? "time_health_winter_min" : "time_primary_school_winter_min");
const demandOf = (v: Village, type: ScenType) => (type === "health" ? v.population || 0 : ((v.primary_age_population as number | null) ?? 0));
const vulOf = (v: Village, type: ScenType) => (type === "health" ? v.equity_intersection : v.school_equity_intersection) === 1;
const prioOf = (v: Village, type: ScenType) => (type === "health" ? v.eari_top20 : v.school_eari_top20) === 1;

/** Effect of a set of sites at a threshold. Same result whatever produced the sites (team plan, live solve, manual choice). */
export function evaluate(data: DataBundle, ids: string[], thr: number, type: ScenType): GainResult {
  const reach = data.reach;
  const complete = !!reach && ids.length > 0 && ids.every((id) => reach.has(id));
  // Best time from any selected site per douar, and how many selected sites reach it within the threshold.
  const best = new Map<string, { t: number; site: string }>();
  const within = new Map<string, number>();
  if (complete) {
    for (const id of ids) {
      for (const [code, t] of reach!.get(id) || []) {
        const b = best.get(code);
        if (!b || t < b.t) best.set(code, { t, site: id });
        if (t <= thr) within.set(code, (within.get(code) ?? 0) + 1);
      }
    }
  }
  const tf = timeField(type);
  const rows: GainRow[] = [];
  const perSite = new Map<string, SiteShare>(ids.map((id) => [id, { people: 0, douars: 0, vul: 0, unique: 0 }]));
  let total = 0, inB = 0, inA = 0, vulTot = 0, vulB = 0, vulA = 0, sumB = 0, sumA = 0, wB = 0, prioLeft = 0, prioLeftPeople = 0;
  for (const v of data.villages) {
    const before = (v[tf] as number | null) ?? null;
    const b = best.get(v.douar_code);
    const after = b ? Math.min(b.t, before ?? Infinity) : before;
    const people = demandOf(v, type), vul = vulOf(v, type);
    const okB = before != null && before <= thr, okA = after != null && after <= thr;
    // Shares over located douars with a computed time, as the team's plans (r2_plans / school_plans) do.
    if (before != null) {
      total += people; if (okB) inB += people; if (okA) inA += people;
      if (vul) { vulTot += people; if (okB) vulB += people; if (okA) vulA += people; }
    }
    if (before != null) { sumB += people * before; sumA += people * (after as number); wB += people; }
    const st: GainStatus = !okB && okA ? "gain" : okB ? "in" : "out";
    const prio = prioOf(v, type);
    if (st === "out" && prio) { prioLeft += 1; prioLeftPeople += people; }
    if (st === "gain" && b) {
      const sh = perSite.get(b.site)!;
      sh.people += people; sh.douars += 1; if (vul) sh.vul += people;
      if ((within.get(v.douar_code) ?? 0) === 1) sh.unique += people;
    }
    if (v.lon != null && v.lat != null) rows.push({ code: v.douar_code, lon: v.lon, lat: v.lat, st, before, after: after === Infinity ? null : after, site: b?.site ?? null, people, vul, prio });
  }
  const gainRows = rows.filter((r) => r.st === "gain").sort((a, b) => b.people - a.people);
  const pct = (a: number, t: number) => (t > 0 ? (100 * a) / t : 0);
  return {
    type, thr, ids, complete, rows, gainRows,
    gainPeople: gainRows.reduce((a, r) => a + r.people, 0),
    gainVul: gainRows.reduce((a, r) => a + (r.vul ? r.people : 0), 0),
    total, covBefore: pct(inB, total), covAfter: pct(inA, total), uncBefore: total - inB, uncAfter: total - inA,
    vulBefore: pct(vulB, vulTot), vulAfter: pct(vulA, vulTot),
    meanBefore: wB ? sumB / wB : 0, meanAfter: wB ? sumA / wB : 0,
    prioLeft, prioLeftPeople, perSite,
  };
}

/** Kept for the introduction and the decision brief: the effect of a list of plan sites. */
export function planGains(data: DataBundle, sites: Site[], thr: number, type: ScenType): GainResult {
  return evaluate(data, sites.map((s) => String(s.site_id)), thr, type);
}

/** What each candidate would bring on its own at a threshold (people, douars, equity group). One pass per candidate. */
export interface Solo { people: number; douars: number; vul: number }
const soloCache = new Map<string, Map<string, Solo>>();
export function soloImpacts(data: DataBundle, thr: number, type: ScenType): Map<string, Solo> {
  const key = `${type}|${thr}|${data.villages.length}`;
  const hit = soloCache.get(key); if (hit) return hit;
  const tf = timeField(type);
  const need = new Map<string, { people: number; vul: boolean }>();
  for (const v of data.villages) {
    const before = (v[tf] as number | null) ?? null;
    if (before == null || before > thr) need.set(v.douar_code, { people: demandOf(v, type), vul: vulOf(v, type) });
  }
  const out = new Map<string, Solo>();
  const key2 = CONFIG.scenarios[type].candidateKey;
  for (const c of data.candidates) {
    if (c[key2] !== 1) continue;
    const s: Solo = { people: 0, douars: 0, vul: 0 };
    for (const [code, t] of data.reach?.get(c.site_id) || []) {
      if (t > thr) continue;
      const n = need.get(code); if (!n) continue;
      s.people += n.people; s.douars += 1; if (n.vul) s.vul += n.people;
    }
    out.set(c.site_id, s);
  }
  soloCache.set(key, out);
  return out;
}

/** Douars a single candidate would bring under the threshold (best first), for the site detail. */
export interface SoloDouar { code: string; before: number | null; after: number; people: number; vul: boolean }
export function soloDouars(data: DataBundle, id: string, thr: number, type: ScenType): SoloDouar[] {
  const tf = timeField(type), out: SoloDouar[] = [];
  for (const [code, t] of data.reach?.get(id) || []) {
    if (t > thr) continue;
    const v = data.byCode.get(code); if (!v) continue;
    const before = (v[tf] as number | null) ?? null;
    if (before != null && before <= thr) continue;
    out.push({ code, before, after: t, people: demandOf(v, type), vul: vulOf(v, type) });
  }
  return out.sort((a, b) => b.people - a.people);
}

/** Sites of a manual selection, in the same shape as a plan's sites (for the map and the lists). */
export function candidateSites(data: DataBundle, ids: string[], type: ScenType): Site[] {
  const cost = CONFIG.scenarios[type].costMad;
  return ids.map((id) => data.candById.get(id)).filter((c): c is NonNullable<typeof c> => !!c)
    .map((c) => ({ plan_id: "custom", site_id: c.site_id, commune_code: c.commune_code, commune_name_fr: c.commune_name_fr, lon: c.lon, lat: c.lat, cost_mad: cost }));
}
