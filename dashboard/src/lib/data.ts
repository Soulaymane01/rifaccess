// Data access: Taha's API first (docs/platform-handoff.md), handoff files as fallback.
import { CONFIG, TTH_PROVINCES, type ScenType } from "./config";
import { coerce, parseCSV, parseRows } from "./csv";
import type { Commune, DataBundle, FeatureCollection, Manifest, Plan, ProvinceSummary, Row, ScenData, Site, Village } from "./types";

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
  const confidence = p.confidence === "low" ? "unlocated" : (p.confidence || "unlocated");
  return {
    douar_code: String(p.douar_code), douar_name_ar: p.douar_ar || "", commune_code: String(p.commune_code),
    commune_name_fr: p.commune_fr || "", province: p.province_fr || "",
    lat: p.lat ?? (g.length ? g[1] : null), lon: p.lon ?? (g.length ? g[0] : null), geolocation_confidence: confidence,
    population: p.population, households: p.households, vulnerability_pct: p.vulnerability_pct,
    share_under_15: p.share_under_15 ?? null,
    primary_age_population: p.primary_age_population ?? null,
    primary_age_share: p.primary_age_share ?? null,
    primary_enrollment_pct: p.primary_enrollment_pct ?? null,
    share_60_plus: p.share_60_plus ?? null,
    time_health_winter_min: p.time_health_winter_min, time_health_summer_min: p.time_health_summer_min,
    time_primary_school_winter_min: p.time_primary_school_winter_min, time_college_winter_min: p.time_college_winter_min,
    time_hospital_winter_min: p.time_hospital_winter_min, time_road_winter_min: p.time_road_winter_min,
    isolation_score_winter: p.isolation_score_winter, isolated_flag_winter: p.isolated_flag_winter,
    reasons_winter: p.reasons_winter || "", isolation_rank: p.isolation_rank,
    m1_pred_winter_min: r1.m1_pred_cv, m1_p10_winter_min: r1.m1_q10_cv, m1_q90_winter_min: r1.m1_q90_cv,
    eari: p.eari, eari_rank: p.eari_rank, regional_eari_rank: p.regional_eari_rank ?? null,
    regional_isolation_rank: p.regional_isolation_rank ?? null, regional_school_eari_rank: p.regional_school_eari_rank ?? null,
    eari_top20: p.eari_top20, equity_intersection: p.equity_intersection,
    service_bundle: p.service_bundle, access_deficit: p.access_deficit, seasonal_penalty: p.seasonal_penalty,
    capacity_gap: p.capacity_gap, abi_total: p.abi_total, abi_per_capita: p.abi_per_capita,
    prediction_source: p.prediction_source ?? null, // API 0.3: stage05_gis | regional_m1_surrogate | m1_cv
    school_eari: p.school_eari ?? null, school_eari_rank: p.school_eari_rank ?? null, school_eari_top20: p.school_eari_top20 ?? null,
    school_equity_intersection: p.school_equity_intersection ?? null, school_access_deficit: p.school_access_deficit ?? null,
    school_seasonal_penalty: p.school_seasonal_penalty ?? null,
    nearest_primary_school_id: p.nearest_primary_school_id ?? null, nearest_primary_school_name: p.nearest_primary_school_name ?? null,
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
  // Every province now has Stage 05 GIS times. Rows without times (unlocated
  // douars) stay available for counts/search but never enter the map analysis.
  const stage05Row = (v: Row) => v.prediction_source === "stage05_gis" || v.time_health_winter_min != null;
  const villages = all.filter(stage05Row);
  const region = all.filter((v) => !stage05Row(v));
  const byC: Record<string, Row[]> = {};
  for (const v of villages) (byC[v.commune_code] = byC[v.commune_code] || []).push(v);
  const communes: Commune[] = (cj.features as Row[]).map((f) => f.properties)
    .filter((p) => String(p.commune_type ?? "").toLowerCase() !== "urban")
    .map((p) => {
    const vs = byC[String(p.commune_code)] || [];
    return {
      commune_code: String(p.commune_code), commune_name_fr: p.commune_name_fr, province: p.province,
      douars: p.douars_count ?? vs.length,
      douars_located: p.douars_located ?? vs.length,
      douars_unlocated: p.douars_unlocated ?? null,
      population: p.rural_population_2024 ?? p.population_2024 ?? vs.reduce((s, v) => s + (v.population || 0), 0),
      population_located: p.population_located ?? null,
      population_unlocated: p.population_unlocated ?? null,
      pct_douars_high_confidence: p.pct_douars_high_confidence ?? (vs.length ? (100 * vs.filter((v) => v.geolocation_confidence === "high").length) / vs.length : null),
      pct_covered_60_winter: p.pct_covered_60_winter, pct_covered_60_summer: p.pct_covered_60_summer,
      population_beyond_60_winter: p.population_beyond_60_winter, mean_time_health_winter_min: p.mean_time_health_winter_min,
      mean_isolation_score_winter: p.mean_isolation_score_winter, mean_eari: p.mean_eari,
      equity_intersection_douars: p.equity_intersection_douars, equity_intersection_population: p.equity_intersection_population,
      mean_school_eari: p.mean_school_eari ?? null, mean_vulnerability_pct: p.mean_vulnerability_pct ?? null, school_equity_intersection_douars: p.school_equity_intersection_douars ?? null,
      school_equity_intersection_population: p.school_equity_intersection_population ?? null,
      r1_priority_rank: p.r1_priority_rank ?? null,
      regional_priority_rank: p.regional_priority_rank ?? null,
    };
  });
  const pilot = new Set(communes.map((c) => c.commune_code));
  const communeGeo: FeatureCollection = {
    type: "FeatureCollection",
    features: (cj.features as Row[]).filter((f) => f.geometry).map((f) => ({
      type: "Feature", geometry: f.geometry,
      properties: {
        commune_code: String(f.properties.commune_code), commune_name_fr: f.properties.commune_name_fr,
        province: f.properties.province, in_pilot: pilot.has(String(f.properties.commune_code)),
      },
    })),
  };
  const facilities: FeatureCollection | null = fj
    ? { type: "FeatureCollection", features: (fj.features as Row[]).map((f) => ({ type: "Feature", geometry: f.geometry, properties: f.properties })) }
    : null;
  if (mj?.isolation?.weights) CONFIG.method.weights = mj.isolation.weights;
  if (mj?.thresholds_min) for (const k of Object.keys(CONFIG.method.thresholds)) if (mj.thresholds_min[k] != null) CONFIG.method.thresholds[k] = mj.thresholds_min[k];
  let manifest: Manifest;
  try { manifest = JSON.parse(await fetchText(CONFIG.layersBase + "tth/manifest.json")); }
  catch {
    try { manifest = JSON.parse(await fetchText(CONFIG.dataBase + "manifest.json")); }
    catch { manifest = { schema_version: "API", generated_at: apiHealth.timestamp || new Date().toISOString() }; }
  }
  return { villages, region, communes, communeGeo, facilities, manifest, methodology: mj };
}

async function loadFromFiles(): Promise<Partial0> {
  // Prefer the consolidated TTH handoff written by
  // scripts/build_tth_frontend_layers.py; fall back to the Chefchaouen root.
  const tth = CONFIG.layersBase + "tth/";
  const [vt, ct, mt] = await Promise.all([
    fetchText(tth + "r1_villages.csv").catch(() => fetchText(CONFIG.dataBase + "r1_villages.csv")),
    fetchText(tth + "r1_communes.csv").catch(() => fetchText(CONFIG.dataBase + "r1_communes.csv")),
    fetchText(tth + "manifest.json").catch(() => fetchText(CONFIG.dataBase + "manifest.json")),
  ]);
  const [communeGeo, facilities] = await Promise.all([
    optionalJSON<FeatureCollection>(CONFIG.layersBase + "communes.geojson"),
    optionalJSON<FeatureCollection>(CONFIG.layersBase + "facilities.geojson"),
  ]);
  const all = parseCSV(vt).map((r) => coerce(r));
  const villages = all.filter((r) => r.lat != null && r.lon != null);
  const region = all.filter((r) => r.lat == null || r.lon == null);
  for (const row of [...villages, ...region]) if (!row.province) row.province = "Chefchaouen";
  const communes = parseCSV(ct).map((r) => coerce<Commune>(r));
  for (const c of communes) if (!c.province) c.province = "Chefchaouen";
  return {
    villages, region, communes, communeGeo, facilities, manifest: JSON.parse(mt), methodology: null,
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
  const [access, severeSummary, seasonRows, legRows, constraintRows] = await Promise.all([
    optionalJSON<DataBundle["access"]>(CONFIG.layersBase + "access_health.json"),
    optionalJSON<DataBundle["severeSummary"]>(CONFIG.layersBase + "severe_summary.json"),
    optionalCSV(CONFIG.layersBase + "season_times.csv"),
    optionalCSV(CONFIG.layersBase + "health_legs.csv"),
    optionalCSV(CONFIG.layersBase + "site_constraints.csv"),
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
  // Only located pilot douars enter the analysis/map. Unlocated rows stay available
  // in byCode for search/diagnostics, but never get a synthetic coordinate.
  const villages = base.villages.filter((row) => row.lat != null && row.lon != null).map((row) => {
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

  // Province coverage: all rows (located + unlocated) for the region selectors.
  const provinceMap = new Map<string, ProvinceSummary>();
  for (const v of byCode.values()) {
    const name = v.province || "Chefchaouen";
    let p = provinceMap.get(name);
    if (!p) {
      p = { province: name, douars: 0, located: 0, unlocated: 0, population: 0, located_population: 0, unlocated_population: 0 };
      provinceMap.set(name, p);
    }
    const pop = Number(v.population) || 0;
    p.douars += 1;
    p.population += pop;
    if (v.lat != null && v.lon != null) {
      p.located += 1;
      p.located_population += pop;
    } else {
      p.unlocated += 1;
      p.unlocated_population += pop;
    }
  }
  const provinceOrder = [...TTH_PROVINCES] as string[];
  const provinces = [...provinceMap.values()].sort((a, b) => {
    const ia = provinceOrder.indexOf(a.province), ib = provinceOrder.indexOf(b.province);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.province.localeCompare(b.province, "fr");
  });

  const siteConstraints = new Map<string, Row>();
  for (const x of constraintRows) {
    siteConstraints.set(String(x.site_id), x);
    if (x.province) siteConstraints.set(`${x.province}:${x.site_id}`, x);
  }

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
    source, apiHealth, manifest: base.manifest, villages, region, provinces, communes: base.communes,
    communeGeo: base.communeGeo, facilities: base.facilities, access, severeSummary, legs,
    siteConstraints,
    methodology: base.methodology, byCode, communeByCode, warning,
  };
}

// ---------- Scenarios ----------
const scenCache: Partial<Record<string, ScenData>> = {};

/** Primary plans only: the high-confidence demand run is a sensitivity (handoff 1.2.0+). */
const primary = (plans: Plan[]) => plans.filter((p) => p.demand_confidence !== "high");

export async function loadScenarios(type: ScenType, source: DataBundle["source"], province: string): Promise<ScenData> {
  if (!province) return { plans: [], sites: [], source, province: "" };
  const key = `${type}:${province}`;
  const cached = scenCache[key];
  if (cached) return cached;
  const cfg = CONFIG.scenarios[type];
  if (source === "api") {
    // Health: /scenarios ; schools: /school-scenarios. Always scope to one
    // province so the UI keeps its 3 objectives × budgets × thresholds.
    const route = type === "health" ? "scenarios" : "school-scenarios";
    try {
      const q = `?province=${encodeURIComponent(province)}`;
      const list = await fetchJSON<{ plans: Plan[] }>(`${CONFIG.api.base}/${route}${q}`);
      const plans = primary(list.plans);
      const details = await Promise.all(plans.map((p) => fetchJSON<Row>(`${CONFIG.api.base}/${route}/${encodeURIComponent(p.plan_id)}${q}`)));
      const sites = details.flatMap((d) => ((d.sites || []) as Row[]).map((f) => ({
        ...f.properties, province, plan_id: d.plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
      }) as Site));
      return (scenCache[key] = { plans, sites, source: "api", province });
    } catch (err) { console.warn(`Scénarios API (${route}, ${province}) indisponibles, fichiers utilisés :`, err); }
  }
  const [pt, st] = await Promise.all([
    fetchText(CONFIG.layersBase + "tth/" + cfg.plans).catch(() => fetchText(CONFIG.dataBase + cfg.plans)),
    fetchText(CONFIG.layersBase + "tth/" + cfg.sites).catch(() => fetchText(CONFIG.dataBase + cfg.sites)),
  ]);
  const plans = primary(parseCSV(pt).map((r) => coerce<Plan>(r)).filter((p) => (p.province ?? "Chefchaouen") === province));
  const sites = parseCSV(st).map((r) => coerce<Site>(r)).filter((s) => (s.province ?? "Chefchaouen") === province);
  return (scenCache[key] = { plans, sites, source: "files", province });
}

/** POST /scenarios/solve for the three objectives (live solve). Throws HttpError (503 when the 05b matrix is missing). */
export async function solveLive(budget: number, threshold: number, highConfidenceOnly: boolean, province: string): Promise<ScenData> {
  const objectives = Object.keys(CONFIG.objectives) as Plan["objective"][];
  const res = await Promise.all(objectives.map((objective) => fetchJSON<Row>(`${CONFIG.api.base}/scenarios/solve`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ budget_mad: budget, threshold_min: threshold, objective, cost_per_site_mad: 4e6, max_per_commune: 1, high_confidence_only: highConfidenceOnly, time_limit_s: 15, province }),
  }, 70000)));
  const plans = res.map((r, i) => ({ ...r, plan_id: r.plan_id || `live_${objectives[i]}`, objective: r.objective || objectives[i], province }) as Plan);
  const sites = res.flatMap((r, i) => ((r.sites || []) as Row[]).map((f) => ({
    ...f.properties, province, plan_id: plans[i].plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
  }) as Site));
  return { plans, sites, source: "api", province };
}

// ---------- Method tables ----------
export interface SensRow { scenario: string; factor: string; value: string; gain: Record<string, number>; vul: Record<string, number>; reached: Record<string, number> }
export interface MethodTables { m1: Row[]; rai: Row[]; thr: Row[]; rank: Row[]; cv: Row[]; eq: Row[]; imp: Row[]; dict: Row[]; eariGroups: Row[]; eari: Row | null; top20: Row[]; sens: SensRow[] }

/** output/tables/r2_sensitivity_summary.csv has a 3-line pandas header (metric / objective / index). */
function parseSensitivity(text: string): SensRow[] {
  const rows = parseRows(text);
  if (rows.length < 4) return [];
  const metric = rows[0], obj = rows[1];
  return rows.slice(3).filter((r) => r[0]).map((r) => {
    const out: SensRow = { scenario: r[0], factor: r[1], value: r[2], gain: {}, vul: {}, reached: {} };
    for (let i = 3; i < r.length; i++) {
      const bucket = metric[i] === "coverage_gain_pp" ? out.gain : metric[i] === "most_vulnerable_newly_covered" ? out.vul : out.reached;
      bucket[obj[i]] = Number(r[i]);
    }
    return out;
  });
}
let tablesCache: MethodTables | null = null;

export async function loadTables(): Promise<MethodTables> {
  if (tablesCache) return tablesCache;
  const names = ["desk_m1_by_confidence", "desk_rai_by_confidence", "desk_threshold_sensitivity", "desk_rank_stability",
    "m1_cv_metrics", "desk_equity", "m1_feature_importance", "feature_dictionary"];
  const [[m1, rai, thr, rank, cv, eq, imp, dict, eariGroups, top20], eari, sensText] = await Promise.all([
    Promise.all([...names, "index_equity_groups", "index_top20_changes"].map((n) => optionalCSV(`${CONFIG.tablesBase}${n}.csv`))),
    optionalJSON<Row>(`${CONFIG.tablesBase}index_spike_summary.json`),
    fetch(`${CONFIG.tablesBase}r2_sensitivity_summary.csv`).then((r) => (r.ok ? r.text() : "")).catch(() => ""),
  ]);
  return (tablesCache = { m1, rai, thr, rank, cv, eq, imp, dict, eariGroups, eari, top20, sens: sensText ? parseSensitivity(sensText) : [] });
}
