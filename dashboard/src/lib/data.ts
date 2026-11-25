// Data access: Taha's API first (docs/platform-handoff.md), handoff files as fallback.
import { CONFIG, type ScenType } from "./config";
import { coerce, parseCSV } from "./csv";
import type { Commune, DataBundle, FeatureCollection, Manifest, Plan, Row, ScenData, Site, Village } from "./types";

export class HttpError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function fetchText(url: string): Promise<string> {
  const r = await fetch(url);
  if (!r.ok) throw new HttpError(`${url} : HTTP ${r.status}`, r.status);
  return r.text();
}

export async function fetchJSON<T = Row>(url: string, init: RequestInit = {}, timeoutMs = 0): Promise<T> {
  const ctl = new AbortController();
  const t = timeoutMs ? setTimeout(() => ctl.abort(), timeoutMs) : null;
  try {
    const r = await fetch(url, { ...init, signal: ctl.signal });
    const body = await r.json().catch(() => null);
    if (!r.ok) throw new HttpError((body && body.detail) || `HTTP ${r.status}`, r.status);
    return body as T;
  } finally { if (t) clearTimeout(t); }
}

const optionalJSON = async <T>(url: string): Promise<T | null> => {
  try { const r = await fetch(url); return r.ok ? ((await r.json()) as T) : null; } catch { return null; }
};
const optionalCSV = async (url: string): Promise<Row[]> => {
  try { const r = await fetch(url); return r.ok ? parseCSV(await r.text()).map((x) => coerce(x)) : []; } catch { return []; }
};

async function detectApi(): Promise<Row | null> {
  if (!CONFIG.api.enabled) return null;
  try {
    const h = await fetchJSON(`${CONFIG.api.base}/health`, {}, CONFIG.api.timeoutMs);
    const ok = h && (h.status === "ok" || h.status === "healthy" || h.database === "connected" || h.database === "ok");
    return ok ? h : null;
  } catch { return null; }
}

/** Map one API douar feature to the handoff row shape used everywhere in the dashboard. */
function douarFromApi(f: Row): Row {
  const p = f.properties || {}, r1 = p.r1 || {}, g = (f.geometry && f.geometry.coordinates) || [];
  return {
    douar_code: String(p.douar_code), douar_name_ar: p.douar_ar || "", commune_code: String(p.commune_code),
    commune_name_fr: p.commune_fr || "", province: p.province_fr || "",
    lat: p.lat ?? g[1], lon: p.lon ?? g[0], geolocation_confidence: p.confidence || "low",
    population: p.population, households: p.households, vulnerability_pct: p.vulnerability_pct,
    share_60_plus: p.share_60_plus ?? null,
    time_health_winter_min: p.time_health_winter_min, time_health_summer_min: p.time_health_summer_min,
    time_primary_school_winter_min: p.time_primary_school_winter_min, time_college_winter_min: p.time_college_winter_min,
    time_hospital_winter_min: p.time_hospital_winter_min, time_road_winter_min: p.time_road_winter_min,
    isolation_score_winter: p.isolation_score_winter, isolated_flag_winter: p.isolated_flag_winter,
    reasons_winter: p.reasons_winter || "", isolation_rank: p.isolation_rank,
    m1_pred_winter_min: r1.m1_pred_cv, m1_p10_winter_min: r1.m1_q10_cv, m1_q90_winter_min: r1.m1_q90_cv,
  };
}

interface Partial0 { villages: Row[]; region: Row[]; communes: Commune[]; communeGeo: FeatureCollection | null; facilities: FeatureCollection | null; manifest: Manifest; methodology: Row | null }

async function loadFromApi(apiHealth: Row): Promise<Partial0> {
  const B = CONFIG.api.base;
  const [dj, cj, fj, mj] = await Promise.all([
    fetchJSON(`${B}/douars?limit=3500`),
    fetchJSON(`${B}/communes?limit=500`),
    fetchJSON(`${B}/facilities?limit=2000`).catch(() => null),
    fetchJSON(`${B}/methodology`).catch(() => null),
  ]);
  const all = (dj.features as Row[]).map(douarFromApi);
  // Pilot douars have Stage 05 GIS times (D-021); the others only carry the regional M1 surrogate.
  const villages = all.filter((v) => v.time_health_winter_min != null);
  const region = all.filter((v) => v.time_health_winter_min == null);
  const byC: Record<string, Row[]> = {};
  for (const v of villages) (byC[v.commune_code] = byC[v.commune_code] || []).push(v);
  const communes: Commune[] = (cj.features as Row[]).map((f) => f.properties).filter((p) => p.r1_priority_rank != null).map((p) => {
    const vs = byC[String(p.commune_code)] || [];
    return {
      commune_code: String(p.commune_code), commune_name_fr: p.commune_name_fr, douars: vs.length,
      population: vs.reduce((s, v) => s + (v.population || 0), 0),
      pct_douars_high_confidence: vs.length ? (100 * vs.filter((v) => v.geolocation_confidence === "high").length) / vs.length : null,
      pct_covered_60_winter: p.pct_covered_60_winter, pct_covered_60_summer: p.pct_covered_60_summer,
      population_beyond_60_winter: p.population_beyond_60_winter, mean_time_health_winter_min: p.mean_time_health_winter_min,
      mean_isolation_score_winter: p.mean_isolation_score_winter, r1_priority_rank: p.r1_priority_rank,
    };
  });
  const pilot = new Set(communes.map((c) => c.commune_code));
  const communeGeo: FeatureCollection = {
    type: "FeatureCollection",
    features: (cj.features as Row[]).filter((f) => f.geometry).map((f) => ({
      type: "Feature", geometry: f.geometry,
      properties: { commune_code: String(f.properties.commune_code), commune_name_fr: f.properties.commune_name_fr, in_pilot: pilot.has(String(f.properties.commune_code)) },
    })),
  };
  const facilities: FeatureCollection | null = fj
    ? { type: "FeatureCollection", features: (fj.features as Row[]).map((f) => ({ type: "Feature", geometry: f.geometry, properties: f.properties })) }
    : null;
  if (mj?.isolation?.weights) CONFIG.method.weights = mj.isolation.weights;
  if (mj?.thresholds_min) for (const k of Object.keys(CONFIG.method.thresholds)) if (mj.thresholds_min[k] != null) CONFIG.method.thresholds[k] = mj.thresholds_min[k];
  let manifest: Manifest;
  try { manifest = JSON.parse(await fetchText(CONFIG.dataBase + "manifest.json")); }
  catch { manifest = { schema_version: "API", generated_at: apiHealth.timestamp || new Date().toISOString() }; }
  return { villages, region, communes, communeGeo, facilities, manifest, methodology: mj };
}

async function loadFromFiles(): Promise<Partial0> {
  const [vt, ct, mt] = await Promise.all([
    fetchText(CONFIG.dataBase + "r1_villages.csv"), fetchText(CONFIG.dataBase + "r1_communes.csv"), fetchText(CONFIG.dataBase + "manifest.json"),
  ]);
  const [communeGeo, facilities] = await Promise.all([
    optionalJSON<FeatureCollection>(CONFIG.layersBase + "communes.geojson"),
    optionalJSON<FeatureCollection>(CONFIG.layersBase + "facilities.geojson"),
  ]);
  return {
    villages: parseCSV(vt).map((r) => coerce(r)), region: [], communes: parseCSV(ct).map((r) => coerce<Commune>(r)),
    communeGeo, facilities, manifest: JSON.parse(mt), methodology: null,
  };
}

/** Drop empty polygons / degenerate rings (simplification artefacts): MapLibre's worker fails on them. */
function cleanPolygons(fc: FeatureCollection | null): FeatureCollection | null {
  if (!fc) return fc;
  const ring = (r: unknown) => Array.isArray(r) && r.length >= 4;
  for (const f of fc.features) {
    const g = f.geometry;
    if (g?.type === "Polygon") g.coordinates = (g.coordinates as unknown[]).filter(ring);
    if (g?.type === "MultiPolygon") {
      g.coordinates = (g.coordinates as unknown[][]).map((poly) => poly.filter(ring)).filter((poly) => poly.length > 0);
    }
  }
  fc.features = fc.features.filter((f) => f.geometry && f.geometry.coordinates && f.geometry.coordinates.length > 0);
  return fc;
}

/** Load everything the dashboard needs. Never throws for optional layers; throws only if the contract is missing. */
export async function loadAll(): Promise<DataBundle> {
  const [access, severeSummary, seasonRows, legRows] = await Promise.all([
    optionalJSON<DataBundle["access"]>(CONFIG.layersBase + "access_health.json"),
    optionalJSON<DataBundle["severeSummary"]>(CONFIG.layersBase + "severe_summary.json"),
    optionalCSV(CONFIG.layersBase + "season_times.csv"),
    optionalCSV(CONFIG.layersBase + "health_legs.csv"),
  ]);
  const apiHealth = await detectApi();
  let base: Partial0, source: DataBundle["source"] = apiHealth ? "api" : "files";
  if (apiHealth) {
    try { base = await loadFromApi(apiHealth); }
    catch (err) { console.warn("API indisponible, retour aux fichiers :", err); source = "files"; base = await loadFromFiles(); }
  } else base = await loadFromFiles();

  const seasons = new Map(seasonRows.map((x) => [String(x.douar_code), x]));
  const legs = new Map(legRows.map((x) => [String(x.douar_code), x]));
  const byCode = new Map<string, Village>();
  const villages = base.villages.map((row) => {
    // Summer / heavy-snow times per service (null = not computed consistently for this douar).
    const sv = seasons.get(String(row.douar_code)) || {};
    row.time_health_severe_min = sv.health_severe_min ?? null;
    for (const [k, f] of [["hospital", "hospital"], ["school", "primary_school"], ["college", "college"], ["road", "road"]]) {
      row[`time_${f}_summer_min`] = sv[`${k}_summer_min`] ?? null;
      row[`time_${f}_severe_min`] = sv[`${k}_severe_min`] ?? null;
    }
    const v = row as Village;
    v.level = CONFIG.levels.find((l) => l.test(v))!;
    byCode.set(v.douar_code, v);
    return v;
  });
  const region = base.region.map((row) => {
    const v = row as Village;
    v.regional = true; v.level = CONFIG.levels[3];
    byCode.set(v.douar_code, v);
    return v;
  });
  const communeByCode = new Map(base.communes.map((c) => [c.commune_code, c]));
  base.communeGeo = cleanPolygons(base.communeGeo);
  if (base.communeGeo) {
    for (const f of base.communeGeo.features) {
      const s = communeByCode.get(String(f.properties.commune_code));
      f.properties.beyond = s && s.pct_covered_60_winter != null ? 100 - s.pct_covered_60_winter : -1;
    }
  }
  const major = Number(String(base.manifest.schema_version).split(".")[0]);
  const warning = base.manifest.schema_version !== "API" && major !== CONFIG.expectedSchemaMajor
    ? `Contrat de données v${base.manifest.schema_version} : version majeure inattendue (v${CONFIG.expectedSchemaMajor}.x attendue). Des colonnes ont pu changer.`
    : undefined;

  return {
    source, apiHealth, manifest: base.manifest, villages, region, communes: base.communes,
    communeGeo: base.communeGeo, facilities: base.facilities, access, severeSummary, legs,
    methodology: base.methodology, byCode, communeByCode, warning,
  };
}

// ---------- Scenarios ----------
const scenCache: Partial<Record<ScenType, ScenData>> = {};

export async function loadScenarios(type: ScenType, source: DataBundle["source"]): Promise<ScenData> {
  const cached = scenCache[type];
  if (cached) return cached;
  const cfg = CONFIG.scenarios[type];
  if (source === "api" && type === "health") {
    try {
      const list = await fetchJSON<{ plans: Plan[] }>(`${CONFIG.api.base}/scenarios`);
      const details = await Promise.all(list.plans.map((p) => fetchJSON<Row>(`${CONFIG.api.base}/scenarios/${encodeURIComponent(p.plan_id)}`)));
      const sites = details.flatMap((d) => ((d.sites || []) as Row[]).map((f) => ({
        ...f.properties, plan_id: d.plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
      }) as Site));
      return (scenCache[type] = { plans: list.plans, sites, source: "api" });
    } catch (err) { console.warn("Scénarios API indisponibles, fichiers utilisés :", err); }
  }
  const [pt, st] = await Promise.all([fetchText(CONFIG.dataBase + cfg.plans), fetchText(CONFIG.dataBase + cfg.sites)]);
  return (scenCache[type] = {
    plans: parseCSV(pt).map((r) => coerce<Plan>(r)),
    sites: parseCSV(st).map((r) => coerce<Site>(r)),
    source: "files",
  });
}

/** POST /scenarios/solve for the three objectives (live solve). Throws HttpError (503 when the 05b matrix is missing). */
export async function solveLive(budget: number, threshold: number, highConfidenceOnly: boolean): Promise<ScenData> {
  const objectives = Object.keys(CONFIG.objectives) as Plan["objective"][];
  const res = await Promise.all(objectives.map((objective) => fetchJSON<Row>(`${CONFIG.api.base}/scenarios/solve`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ budget_mad: budget, threshold_min: threshold, objective, cost_per_site_mad: 4e6, max_per_commune: 1, high_confidence_only: highConfidenceOnly, time_limit_s: 15 }),
  }, 70000)));
  const plans = res.map((r, i) => ({ ...r, plan_id: r.plan_id || `live_${objectives[i]}`, objective: r.objective || objectives[i] }) as Plan);
  const sites = res.flatMap((r, i) => ((r.sites || []) as Row[]).map((f) => ({
    ...f.properties, plan_id: plans[i].plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
  }) as Site));
  return { plans, sites, source: "api" };
}

// ---------- Method tables ----------
export interface MethodTables { m1: Row[]; rai: Row[]; thr: Row[]; rank: Row[]; cv: Row[]; eq: Row[]; imp: Row[]; dict: Row[] }
let tablesCache: MethodTables | null = null;

export async function loadTables(): Promise<MethodTables> {
  if (tablesCache) return tablesCache;
  const names = ["desk_m1_by_confidence", "desk_rai_by_confidence", "desk_threshold_sensitivity", "desk_rank_stability",
    "m1_cv_metrics", "desk_equity", "m1_feature_importance", "feature_dictionary"];
  const [m1, rai, thr, rank, cv, eq, imp, dict] = await Promise.all(names.map((n) => optionalCSV(`${CONFIG.tablesBase}${n}.csv`)));
  return (tablesCache = { m1, rai, thr, rank, cv, eq, imp, dict });
}
