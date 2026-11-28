/* RifAccess — page 1 : carte d'enclavement.
 * Reads the handoff contract (schema 1.3.0): r1_villages.csv, r1_communes.csv, manifest.json.
 * No build step: plain JS + MapLibre GL from a CDN.
 */
(() => {
  "use strict";
  const C = window.RIFACCESS_CONFIG;
  const $ = (s) => document.querySelector(s);
  const fmt = (n, d = 0) => (n == null || Number.isNaN(n) ? "–" : Number(n).toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d }));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

  const state = {
    season: "winter",
    indicator: "score",
    conf: new Set(["high", "medium", "unlocated"]),
    selected: null,          // douar_code
    commune: null,           // commune_code
    villages: [], communes: [], manifest: null, communeGeo: null, facilities: null,
    layers: { ...C.layers }, legendOpen: false, distOpen: true,
    view: "map",
    scen: { type: "health", budget: null, threshold: null, objective: "balanced", data: {}, mode: "pre", custom: null },
    scope: "pilot", source: "files", region: null,
    list: { commune: "", level: "", conf: new Set(["high", "medium", "unlocated"]), q: "", sort: "isolation_rank", dir: 1 },
    brief: { commune: "" },
    byCode: new Map(), communeByCode: new Map(),
    map: null, mapReady: false,
  };

  // ---------- Data loading ----------
  function parseCSV(text) {
    text = text.replace(/^\ufeff/, "");
    const rows = []; let row = [], field = "", q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) {
        if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
        else if (c === '"') q = false;
        else field += c;
      } else if (c === '"') q = true;
      else if (c === ",") { row.push(field); field = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(field); field = ""; if (row.length > 1 || row[0] !== "") rows.push(row); row = [];
      } else field += c;
    }
    if (field !== "" || row.length) { row.push(field); rows.push(row); }
    const head = rows.shift();
    return rows.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i]])));
  }
  const STRING_COLS = new Set(["douar_code", "douar_name_ar", "commune_code", "commune_name_fr", "province", "geolocation_confidence", "reasons_winter",
    "plan_id", "objective", "selected_site_ids", "selected_communes", "status", "display_name", "site_id"]);
  function coerce(rec) {
    for (const k in rec) {
      if (STRING_COLS.has(k)) continue;
      const v = rec[k];
      if (v === "" || v == null) { rec[k] = null; continue; }
      const n = Number(v);
      rec[k] = Number.isNaN(n) ? v : n; // keep text columns (e.g. "high", "Q1 lowest") as text
    }
    if (rec.geolocation_confidence === "low") rec.geolocation_confidence = "unlocated";
    return rec;
  }
  async function fetchText(name) {
    const res = await fetch(C.dataBase + name);
    if (!res.ok) throw new Error(`${name} : HTTP ${res.status}`);
    return res.text();
  }

  // ---------- Data source: Taha's API first, handoff files as fallback ----------
  async function fetchJSON(url, opts = {}, timeoutMs = 0) {
    const ctl = new AbortController();
    const t = timeoutMs ? setTimeout(() => ctl.abort(), timeoutMs) : null;
    try {
      const r = await fetch(url, { ...opts, signal: ctl.signal });
      const body = await r.json().catch(() => null);
      if (!r.ok) { const e = new Error((body && body.detail) || `HTTP ${r.status}`); e.status = r.status; throw e; }
      return body;
    } finally { if (t) clearTimeout(t); }
  }
  async function detectApi() {
    if (!C.api || !C.api.enabled) return false;
    try {
      const h = await fetchJSON(C.api.base + "/health", {}, C.api.timeoutMs);
      state.apiHealth = h;
      return !!h && (h.status === "ok" || h.status === "healthy" || h.database === "connected" || h.database === "ok");
    } catch { return false; }
  }

  // Map one API douar feature to the handoff row shape used everywhere in the page.
  function douarFromApi(f) {
    const p = f.properties || {}, r1 = p.r1 || {}, g = (f.geometry && f.geometry.coordinates) || [];
    return {
      douar_code: String(p.douar_code), douar_name_ar: p.douar_ar || "", commune_code: String(p.commune_code),
      commune_name_fr: p.commune_fr || "", province: p.province_fr || "",
      lat: p.lat ?? g[1] ?? null, lon: p.lon ?? g[0] ?? null, geolocation_confidence: (p.confidence === "low" ? "unlocated" : p.confidence) || "unlocated", confidence_score: p.confidence_score,
      population: p.population, households: p.households, vulnerability_pct: p.vulnerability_pct,
      share_60_plus: p.share_60_plus ?? null, share_under_15: p.share_under_15 ?? null,
      time_health_winter_min: p.time_health_winter_min, time_health_summer_min: p.time_health_summer_min,
      time_primary_school_winter_min: p.time_primary_school_winter_min, time_college_winter_min: p.time_college_winter_min,
      time_hospital_winter_min: p.time_hospital_winter_min, time_road_winter_min: p.time_road_winter_min,
      isolation_score_winter: p.isolation_score_winter, isolated_flag_winter: p.isolated_flag_winter,
      rai_classic: p.rai_classic, rai_time_winter: p.rai_time_winter, reasons_winter: p.reasons_winter || "",
      isolation_rank: p.isolation_rank,
      eari: p.eari, eari_rank: p.eari_rank, eari_top20: p.eari_top20,
      equity_intersection: p.equity_intersection,
      service_bundle: p.service_bundle, access_deficit: p.access_deficit,
      seasonal_penalty: p.seasonal_penalty, capacity_gap: p.capacity_gap,
      abi_total: p.abi_total, abi_per_capita: p.abi_per_capita,
      m1_pred_winter_min: r1.m1_pred_cv, m1_p10_winter_min: r1.m1_q10_cv, m1_q90_winter_min: r1.m1_q90_cv,
    };
  }

  async function loadFromApi() {
    const B = C.api.base;
    const [dj, cj, fj, mj] = await Promise.all([
      fetchJSON(`${B}/douars?limit=3500`),
      fetchJSON(`${B}/communes?limit=500`),
      fetchJSON(`${B}/facilities?limit=2000`).catch(() => null),
      fetchJSON(`${B}/methodology`).catch(() => null),
    ]);
    const all = dj.features.map(douarFromApi);
    // Pilot douars have Stage 05 GIS times (D-021); the others only carry the regional M1 surrogate.
    state.villages = all.filter((v) => v.time_health_winter_min != null);
    state.region = all.filter((v) => v.time_health_winter_min == null);
    // Communes: pilot statistics rebuilt from the API (r1_communes columns) + douar counts from the pilot douars.
    const byC = {};
    for (const v of state.villages) (byC[v.commune_code] = byC[v.commune_code] || []).push(v);
    state.communes = cj.features.map((f) => f.properties).filter((p) => p.r1_priority_rank != null).map((p) => {
      const vs = byC[String(p.commune_code)] || [];
      return {
        commune_code: String(p.commune_code), commune_name_fr: p.commune_name_fr, douars: vs.length,
        population: vs.reduce((s, v) => s + (v.population || 0), 0),
        pct_douars_high_confidence: vs.length ? 100 * vs.filter((v) => v.geolocation_confidence === "high").length / vs.length : null,
        pct_covered_60_winter: p.pct_covered_60_winter, pct_covered_60_summer: p.pct_covered_60_summer,
        population_beyond_60_winter: p.population_beyond_60_winter, mean_time_health_winter_min: p.mean_time_health_winter_min,
        mean_isolation_score_winter: p.mean_isolation_score_winter, r1_priority_rank: p.r1_priority_rank,
      };
    });
    const pilot = new Set(state.communes.map((c) => c.commune_code));
    state.communeGeo = { type: "FeatureCollection", features: cj.features.filter((f) => f.geometry).map((f) => ({
      type: "Feature", geometry: f.geometry,
      properties: { commune_code: String(f.properties.commune_code), commune_name_fr: f.properties.commune_name_fr,
        commune_type: f.properties.commune_type, province: f.properties.province, in_pilot: pilot.has(String(f.properties.commune_code)) },
    })) };
    state.facilities = fj ? { type: "FeatureCollection", features: fj.features.map((f) => ({ type: "Feature", geometry: f.geometry, properties: f.properties })) } : null;
    state.methodology = mj;
    if (mj && mj.isolation && mj.isolation.weights) C.method.weights = mj.isolation.weights;
    if (mj && mj.thresholds_min) for (const k of Object.keys(C.method.thresholds)) if (mj.thresholds_min[k] != null) C.method.thresholds[k] = mj.thresholds_min[k];
    // The manifest (headline numbers, caveats) stays in the handoff folder.
    try { state.manifest = JSON.parse(await fetchText("manifest.json")); }
    catch { state.manifest = { schema_version: "API", generated_at: (state.apiHealth && state.apiHealth.timestamp) || new Date().toISOString(), headline: {} }; }
  }

  async function loadFromFiles() {
    const [vt, ct, mt] = await Promise.all([fetchText("r1_villages.csv"), fetchText("r1_communes.csv"), fetchText("manifest.json")]);
    state.manifest = JSON.parse(mt);
    state.villages = parseCSV(vt).map(coerce);
    state.communes = parseCSV(ct).map(coerce);
    const opt = async (name) => {
      try { const r = await fetch(C.layersBase + name); return r.ok ? r.json() : null; } catch { return null; }
    };
    [state.communeGeo, state.facilities] = await Promise.all([opt("communes.geojson"), opt("facilities.geojson")]);
  }

  async function load() {
    try { const r = await fetch(C.layersBase + "access_health.json"); state.access = r.ok ? await r.json() : null; } catch { state.access = null; }
    // Severe winter (heavy snow) times, Stage 05 working file, only where its moderate total matches the contract.
    try {
      const [r, s] = await Promise.all([fetch(C.layersBase + "season_times.csv"), fetch(C.layersBase + "severe_summary.json")]);
      state.severe = new Map(r.ok ? parseCSV(await r.text()).map(coerce).map((x) => [String(x.douar_code), x]) : []);
      state.severeSummary = s.ok ? await s.json() : null;
    } catch { state.severe = new Map(); state.severeSummary = null; }
    // Walk + drive split of the health-centre trip (Stage 05 legs), only where it matches the contract total.
    try {
      const r = await fetch(C.layersBase + "health_legs.csv");
      state.legs = new Map(r.ok ? parseCSV(await r.text()).map(coerce).map((x) => [String(x.douar_code), x]) : []);
    } catch { state.legs = new Map(); }
    state.source = (await detectApi()) ? "api" : "files";
    if (state.source === "api") {
      try { await loadFromApi(); }
      catch (err) { console.warn("API indisponible, retour aux fichiers :", err); state.source = "files"; state.region = null; await loadFromFiles(); }
    } else await loadFromFiles();
    for (const v of state.villages) {
      // Summer / heavy-snow times per service (null = not computed consistently for this douar).
      const sv = (state.severe && state.severe.get(v.douar_code)) || {};
      v.time_health_severe_min = sv.health_severe_min ?? null;
      for (const [k, f] of [["hospital", "hospital"], ["school", "primary_school"], ["college", "college"], ["road", "road"]]) {
        v[`time_${f}_summer_min`] = sv[`${k}_summer_min`] ?? null;
        v[`time_${f}_severe_min`] = sv[`${k}_severe_min`] ?? null;
      }
      v.level = C.levels.find((l) => l.test(v));
      state.byCode.set(v.douar_code, v);
    }
    for (const c of state.communes) state.communeByCode.set(c.commune_code, c);
    for (const v of state.region || []) { v.regional = true; state.byCode.set(v.douar_code, v); }
    if (state.communeGeo) {
      for (const f of state.communeGeo.features) {
        const s = state.communeByCode.get(f.properties.commune_code);
        f.properties.beyond = s ? 100 - s.pct_covered_60_winter : -1;
      }
    }
    const major = Number(String(state.manifest.schema_version).split(".")[0]);
    if (state.manifest.schema_version !== "API" && major !== C.expectedSchemaMajor) {
      showError(`Contrat de données v${esc(state.manifest.schema_version)} : version majeure inattendue (v${C.expectedSchemaMajor}.x attendue). Des colonnes ont pu changer.`);
    }
  }

  // ---------- Helpers ----------
  const SEASON_NAME = { summer: "été", winter: "hiver", severe: "neige forte" };
  function indicatorField(key = state.indicator) {
    const ind = C.indicators[key];
    return typeof ind.field === "string" ? ind.field : ind.field[state.season];
  }
  function visible(v) { return state.conf.has(v.geolocation_confidence); }

  const REASONS = [
    [/^walk_to_paved_road_(\d+)_min$/, (m) => `Route goudronnée à ${m[1]} min à pied`],
    [/^health_centre_over_threshold_by_(\d+)_min$/, (m) => `Centre de santé : ${m[1]} min au-delà du seuil de ${C.thresholdMin} min`],
    [/^primary_school_(\d+)_min$/, (m) => `École primaire à ${m[1]} min`],
    [/^college_(\d+)_min$/, (m) => `Collège à ${m[1]} min`],
    [/^hospital_(\d+)_min$/, (m) => `Hôpital à ${m[1]} min`],
    [/^no_paved_road_within_([\d.]+)_km$/, (m) => `Aucune route goudronnée à moins de ${m[1].replace(".", ",")} km`],
    [/^within_all_thresholds$/, () => "Tous les services sont dans les seuils"],
  ];
  function reasons(str) {
    if (!str) return [];
    return str.split(";").map((s) => s.trim()).filter(Boolean).map((code) => {
      for (const [re, f] of REASONS) { const m = code.match(re); if (m) return f(m); }
      return code.replace(/_/g, " ");
    });
  }

  const ICON = (d) => `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#1e40af" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const I = {
    pop: ICON('<circle cx="9" cy="8" r="3.2"/><path d="M3 19c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5"/><circle cx="17" cy="9" r="2.5"/><path d="M16 13.6c2.8.2 5 2.2 5 5.4"/>'),
    road: ICON('<path d="M8 3 5 21M16 3l3 18M12 4v3M12 11v3M12 18v2"/>'),
    health: ICON('<rect x="3" y="3" width="18" height="18" rx="5"/><path d="M12 8v8M8 12h8"/>'),
    hosp: ICON('<path d="M4 21V7l8-4 8 4v14"/><path d="M12 9v6M9 12h6M9 21v-3h6v3"/>'),
    school: ICON('<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c3 2 9 2 12 0v-5"/>'),
    college: ICON('<path d="M4 19V8l8-4 8 4v11"/><path d="M8 19v-6h8v6"/>'),
    warn: '<svg width="18" height="18" viewBox="0 0 24 24"><path d="M12 3 2 20h20z" fill="#dc2626"/><path d="M12 10v4M12 17h.01" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/></svg>',
    ok: '<svg width="18" height="18" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" fill="#16a34a"/><path d="M7 12l3 3 7-7" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round"/></svg>',
  };
  const CONF_COLOR = { high: "#16a34a", medium: "#d97706", unlocated: "#dc2626" };

  // ---------- Sidebar headline ----------
  function renderHeadline() {
    const t = C.thresholdMin;
    const all = state.villages;
    const pop = all.reduce((s, v) => s + (v.population || 0), 0);
    const beyond = all.filter((v) => v.time_health_winter_min > t).reduce((s, v) => s + (v.population || 0), 0);
    const hi = all.filter((v) => v.geolocation_confidence === "high");
    const hiPop = hi.reduce((s, v) => s + (v.population || 0), 0);
    const hiBeyond = hi.filter((v) => v.time_health_winter_min > t).reduce((s, v) => s + (v.population || 0), 0);
    $("#headline").innerHTML = `
      <div class="big">${fmt(beyond)}</div>
      <p>habitants à plus de ${t} min d'un centre de santé en hiver (${fmt(100 * beyond / pop, 1)} % de la population rurale du pilote).</p>
      <small>Douars à géolocalisation haute confiance seulement : ${fmt(100 * hiBeyond / hiPop, 1)} %.</small>
      ${state.severeSummary ? `<small style="color:#7f1d1d">En cas de neige forte : <b>${fmt(state.severeSummary.pop_beyond_60.severe)}</b> habitants (${fmt(100 * state.severeSummary.pop_beyond_60.severe / state.severeSummary.pop_total, 1)} %).</small>` : ""}`;
    $("#nDouars").textContent = fmt(all.length);
    $("#source").innerHTML = state.source === "api"
      ? `<span class="src-badge api">● API RifAccess</span> données servies par le backend (PostGIS)`
      : `<span class="src-badge files">● Fichiers</span> output/handoff (API non détectée)`;
    if (state.region && state.region.length) {
      const pill = document.createElement("div");
      pill.className = "pill seg"; pill.setAttribute("role", "group");
      pill.innerHTML = `<span class="lbl">Périmètre</span><button data-scope="pilot" class="on">Pilote</button><button data-scope="region">Région TTH (${fmt(state.villages.length + state.region.length)})</button>`;
      $(".top").insertBefore(pill, $(".top").children[1]);
      pill.addEventListener("click", (e) => { const b = e.target.closest("[data-scope]"); if (b) setScope(b.dataset.scope); });
    }
    $("#schema").textContent = `Contrat de données v${state.manifest.schema_version} · ${state.manifest.generated_at.slice(0, 10)}`;
  }

  // ---------- Legend ----------
  function renderLegend() {
    const ind = C.indicators[state.indicator];
    const s = ind.stops, u = ind.unit === "min" ? " min" : "";
    const open = state.legendOpen;
    const dot = (color, r = 5, extra = "") => `<svg width="14" height="14"><circle cx="7" cy="7" r="${r}" fill="${color}" stroke="#fff" stroke-width="1.5" ${extra}/></svg>`;
    const items = [
      `${dot("#64748b", 5, 'fill-opacity=".35" stroke="#64748b"')}Position peu fiable`,
      ...(state.facilities ? Object.entries(C.facilityTypes).filter(([, t]) => state.layers[t.group]).map(([k, t]) => {
        const ic = facilityIcon(k);
        return `${ic ? `<img src="${ic.url}" width="16" height="16" alt="">` : dot(t.color)}${t.label}`;
      }) : []),
    ];
    $("#legend").innerHTML = `
      <button class="lg-head" data-toggle="legend" aria-expanded="${open}">
        <span class="lbl">${esc(ind.label)} · ${ind.winterOnly ? "hiver" : SEASON_NAME[state.season]}</span><span class="chev">${open ? "▴" : "▾"}</span>
      </button>
      <div class="ramp" style="background:linear-gradient(90deg,${C.rampColors.join(",")})"></div>
      <div class="ramp-labels"><span>${s[0]}${u}</span><span>${s[2]}${u}</span><span>${s[3]}+${u}</span></div>
      ${state.access && state.layers.access ? `<div class="lbl" style="margin-top:8px">Fond : temps au centre de santé · ${state.season === "summer" ? "été" : "hiver modéré"}${state.season === "severe" ? " (pas de carte neige forte)" : ""}</div>
        <div class="ramp" style="background:linear-gradient(90deg,${state.access.colors.map((c, i) => `${c} ${[0, 12.5, 25, 50, 75, 100][i]}%`).join(",")});opacity:.8"></div>
        <div class="ramp-labels"><span>0</span><span>30</span><span>60</span><span>120</span><span>240+ min</span></div>` : ""}
      ${open ? `
        <div class="lg-grid">${items.map((x) => `<span>${x}</span>`).join("")}</div>
        <div class="layers">
          ${state.access ? `<label><input type="checkbox" data-layer="access" ${state.layers.access ? "checked" : ""}> Temps d'accès</label>` : ""}
          ${state.communeGeo ? `<label><input type="checkbox" data-layer="communes" ${state.layers.communes ? "checked" : ""}> Communes</label>` : ""}
          ${state.facilities ? `<label><input type="checkbox" data-layer="health" ${state.layers.health ? "checked" : ""}> Santé</label>
          <label><input type="checkbox" data-layer="schools" ${state.layers.schools ? "checked" : ""}> Écoles</label>` : ""}
        </div>
        <div class="note">Taille = population · seuil ${C.thresholdMin} min (hiver)${state.access ? " · fond calculé tous les 90 m par le moteur d'accès (étape 05)" : ""}</div>` : ""}`;
  }

  // ---------- Distribution ("Qui est enclavé ?") ----------
  function renderDist() {
    const vis = state.villages.filter(visible);
    const total = vis.reduce((s, v) => s + (v.population || 0), 0) || 1;
    const rows = C.levels.map((l) => {
      const vs = vis.filter((v) => v.level.id === l.id);
      return { ...l, pop: vs.reduce((s, v) => s + (v.population || 0), 0), n: vs.length };
    });
    const iso = rows[0].pop + rows[1].pop;
    const bar = rows.map((r) => `<i style="width:${100 * r.pop / total}%;background:${r.color}" title="${r.label} : ${fmt(r.n)} douars · ${fmt(r.pop)} hab."></i>`).join("");
    const open = state.distOpen;
    $("#dist").innerHTML = `
      <button class="lg-head" data-toggle="dist" aria-expanded="${open}">
        <span><b class="big">${fmt(100 * iso / total)} %</b> de la population isolée <span class="muted">(${fmt(iso)} hab.)</span></span><span class="chev">${open ? "▴" : "▾"}</span>
      </button>
      <div class="stack">${bar}</div>
      ${open ? `<div class="dist-list">${rows.map((r) => `<span title="${fmt(r.n)} douars · ${fmt(r.pop)} hab."><i style="background:${r.color}"></i>${r.label} <b>${fmt(100 * r.pop / total)} %</b></span>`).join("")}</div>
      <div class="note">Hiver${state.conf.size < 3 ? ` · confiance ${[...state.conf].map((c) => C.confidenceLabels[c].toLowerCase()).join(", ")}` : ""}</div>` : ""}`;
  }

  // ---------- Cards ----------
  // One compact row: icon · label · value (red + ⚠ when the pipeline flagged it).
  function timeRow(icon, label, value, sub, flagged) {
    return `<div class="row${flagged ? " flag" : ""}">${icon}<span class="rl">${label}${sub ? `<small>${sub}</small>` : ""}</span>
      <b>${value == null ? "–" : fmt(value) + " min"}${flagged ? " ⚠" : ""}</b></div>`;
  }

  // Douar outside the pilot: no GIS routing, only the regional M1 surrogate (platform-handoff.md, rule 4).
  function renderRegionalCard(v) {
    const confLbl = (C.confidenceLabels[v.geolocation_confidence] || v.geolocation_confidence).toLowerCase();
    $("#card").innerHTML = `
      <button class="close" aria-label="Fermer">✕</button>
      <h2 dir="rtl" lang="ar">${esc(v.douar_name_ar || v.douar_code)}</h2>
      <div class="sub">${esc(v.commune_name_fr)} · province ${esc(v.province)} · ${fmt(v.population)} hab.</div>
      <div class="badges">
        <span class="badge" style="background:#64748b">Hors pilote</span>
        <span class="conf" style="color:${CONF_COLOR[v.geolocation_confidence]}"><i style="background:${CONF_COLOR[v.geolocation_confidence]}"></i>confiance ${confLbl}</span>
      </div>
      <div class="rows">
        ${timeRow(I.health, "Centre de santé ❄", v.m1_pred_winter_min, `estimation du modèle · fourchette ${fmt(Math.max(0, v.m1_p10_winter_min ?? 0))}–${fmt(v.m1_q90_winter_min)} min`, false)}
      </div>
      <div class="warnbox">Prédit par le modèle (M1 régional), pas calculé sur le réseau routier. Ce modèle sert au repérage : il classe mal les douars entre eux (R² 0,04 hors pilote). Le score d'isolement n'existe que dans le pilote Chefchaouen.</div>
      <div class="src">Source : API RifAccess (table r1_m1_tth, étape 14).</div>`;
    $("#card").hidden = false;
  }

  // "60 min à pied + 50 min en voiture" — the two legs of the trip to the health centre.
  function legsBar(v, summer) {
    const L = state.legs && state.legs.get(v.douar_code); if (!L) return "";
    const w = summer ? L.walk_summer_min : L.walk_winter_min, d = summer ? L.drive_summer_min : L.drive_winter_min;
    if (w == null || d == null) return "";
    const tot = w + d || 1;
    return `<div class="legs" title="Détail du trajet calculé par le moteur d'accès (étape 05) : marche selon la pente jusqu'au réseau routier (piste ou route), puis trajet en véhicule">
      <div class="legbar"><i class="walk" style="width:${100 * w / tot}%"></i><i class="drive" style="width:${100 * d / tot}%"></i></div>
      <div class="leglbl"><span>🚶 ${fmt(w)} min à pied</span><span>🚗 ${fmt(d)} min en véhicule</span></div></div>`;
  }

  function renderVillageCard(v) {
    if (v.regional) return renderRegionalCard(v);
    const t = C.thresholdMin;
    const lvl = v.level;
    const codes = (v.reasons_winter || "").split(";").map((s) => s.trim());
    const has = (prefix) => codes.some((c) => c.startsWith(prefix));
    const p10 = Math.max(0, v.m1_p10_winter_min ?? 0);
    const summer = state.season === "summer", severe = state.season === "severe";
    const seasonIcon = summer ? "☀" : severe ? "❄❄" : "❄";
    // Value of one service for the selected season. Falls back to winter, clearly labelled, when not computed.
    const svcRow = (icon, label, field, thrKey, reasonPrefix, extraSub) => {
      const win = v[`time_${field}_winter_min`];
      const val = summer ? v[`time_${field}_summer_min`] : severe ? v[`time_${field}_severe_min`] : win;
      const missing = !summer && !severe ? false : val == null;
      const shown = missing ? win : val;
      const thr = C.method.thresholds[thrKey];
      const flagged = !summer && !severe ? has(reasonPrefix) : (!missing && thr != null && shown > thr);
      let sub = missing ? `${SEASON_NAME[state.season]} non calculé · valeur d'hiver` : (summer || severe) ? `hiver ${fmt(win)} min` : null;
      if (extraSub) sub = sub ? `${sub} · ${extraSub}` : extraSub;
      return timeRow(icon, `${label} ${seasonIcon}`, shown, sub, flagged).replace('class="row', missing ? 'class="row na' : 'class="row');
    };
    // Reasons that the time rows do not already show.
    const extra = reasons(codes.filter((c) => c.startsWith("no_paved_road") || c === "within_all_thresholds").join(";"));
    const commune = state.communeByCode.get(v.commune_code);
    const confLbl = (C.confidenceLabels[v.geolocation_confidence] || v.geolocation_confidence).toLowerCase();
    $("#card").innerHTML = `
      <button class="close" aria-label="Fermer">✕</button>
      <h2 dir="rtl" lang="ar">${esc(v.douar_name_ar)}</h2>
      <div class="sub">${esc(v.commune_name_fr)} · ${fmt(v.population)} hab.${v.share_60_plus == null ? "" : ` · ${fmt(v.share_60_plus)} % ≥ 60 ans`}</div>
      <div class="badges">
        <span class="badge" style="background:${lvl.color}">${lvl.label} · ${fmt(v.isolation_score_winter)}/100</span>
        <span class="conf" style="color:${CONF_COLOR[v.geolocation_confidence]}"><i style="background:${CONF_COLOR[v.geolocation_confidence]}"></i>confiance ${confLbl}</span>
      </div>
      ${v.geolocation_confidence === "unlocated" ? `<div class="warnbox">Sans coordonnées : ce douar est conservé dans l'inventaire mais ne peut pas être cartographié ni évalué sur l'accès.</div>` : ""}
      <div class="rows">
        ${svcRow(I.health, "Centre de santé", "health", "health_centre", "health_centre_", summer || severe ? null : `M1 ${fmt(p10)}–${fmt(v.m1_q90_winter_min)}`)}
        ${severe ? "" : legsBar(v, summer)}
        ${svcRow(I.hosp, "Hôpital", "hospital", "hospital", "hospital_")}
        ${svcRow(I.school, "École primaire", "primary_school", "primary_school", "primary_school_")}
        ${svcRow(I.college, "Collège", "college", "college", "college_")}
        ${svcRow(I.road, "Route goudronnée", "road", "road", "walk_to_paved_road_", "à pied")}
      </div>
      ${extra.length ? `<div class="extra">${extra.map((r) => esc(r)).join(" · ")}</div>` : ""}
      <div class="src">${summer || severe ? `Temps en ${SEASON_NAME[state.season]} (moteur d'accès, étape 05) · ⚠ = au-delà du seuil du service · gris = non calculé pour cette saison` : "Temps en hiver · ⚠ = signalé comme cause d'isolement · M1 = estimation SIG (80 %)"} · 🚶 = marche jusqu'à la piste ou route la plus proche, 🚗 = suite en véhicule</div>
      <button class="btn" data-commune="${esc(v.commune_code)}">${esc(v.commune_name_fr)}${commune ? ` · priorité ${commune.r1_priority_rank}/${state.communes.length}` : ""} →</button>`;
    $("#card").hidden = false;
  }

  function renderCommuneCard(c) {
    const douars = state.villages.filter((v) => v.commune_code === c.commune_code);
    const isolated = douars.filter((v) => v.isolated_flag_winter === 1).length;
    $("#card").innerHTML = `
      <button class="close" aria-label="Fermer">✕</button>
      <h2 style="font-family:Inter">${esc(c.commune_name_fr)}</h2>
      <div class="sub">Commune rurale · Province de Chefchaouen</div>
      <div class="badge" style="background:linear-gradient(90deg,#2563eb,#1d4ed8)">Priorité R1 <small>· ${c.r1_priority_rank} / ${state.communes.length}</small></div>
      <div class="stat-grid">
        <div class="stat"><b>${fmt(c.population)}</b><span>habitants · ${fmt(c.douars)} douars</span></div>
        <div class="stat"><b>${fmt(isolated)}</b><span>douars isolés (hiver)</span></div>
        <div class="stat"><b>${fmt(c.pct_covered_60_winter)} %</b><span>à moins de ${C.thresholdMin} min · hiver</span></div>
        <div class="stat"><b>${fmt(c.pct_covered_60_summer)} %</b><span>à moins de ${C.thresholdMin} min · été</span></div>
        <div class="stat"><b>${fmt(c.population_beyond_60_winter)}</b><span>habitants au-delà de ${C.thresholdMin} min</span></div>
        <div class="stat"><b>${fmt(c.mean_time_health_winter_min)} min</b><span>temps moyen au centre de santé</span></div>
      </div>
      <div class="conf" style="color:#475569;margin-top:14px"><i style="background:#94a3b8"></i>${fmt(c.pct_douars_high_confidence)} % des douars géolocalisés avec confiance haute</div>
      <button class="btn" data-list-commune="${esc(c.commune_code)}">Voir les ${fmt(c.douars)} douars de la commune →</button>
      <div class="src">Moyennes pondérées par la population · hiver modéré.</div>`;
    $("#card").hidden = false;
  }

  function closeCard() {
    $("#card").hidden = true; state.selected = null; state.commune = null; updateSelection(); removePin();
  }

  // ---------- Map ----------
  function geojson() {
    const field = indicatorField();
    return {
      type: "FeatureCollection",
      features: state.villages.filter((v) => v.lat != null && v.lon != null && Number.isFinite(+v.lat) && Number.isFinite(+v.lon)).map((v) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [v.lon, v.lat] },
        properties: { code: v.douar_code, commune: v.commune_code, conf: v.geolocation_confidence, pop: v.population || 0, val: v[field] ?? -1 },
      })),
    };
  }
  function colorExpr() {
    const s = C.indicators[state.indicator].stops, c = C.rampColors;
    return ["case", ["<", ["get", "val"], 0], "#94a3b8",
      ["interpolate", ["linear"], ["get", "val"], s[0], c[0], s[1], c[1], s[2], c[2], s[3], c[3]]];
  }
  function confFilter() { return ["in", ["get", "conf"], ["literal", [...state.conf]]]; }

  function initMap() {
    if (!window.maplibregl) {
      showError("MapLibre n'a pas pu être chargé (pas d'accès Internet ?). Les panneaux fonctionnent, mais pas la carte.");
      return;
    }
    const b = C.basemap;
    const map = new maplibregl.Map({
      container: "map",
      center: C.view.center, zoom: C.view.zoom, pitch: C.view.pitch, bearing: C.view.bearing,
      maxPitch: 75, attributionControl: { compact: true },
      style: {
        version: 8,
        glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
        sources: {
          sat: { type: "raster", tiles: [b.satellite], tileSize: 256, maxzoom: 18, attribution: b.satelliteAttribution },
          dem: { type: "raster-dem", tiles: [b.terrain], tileSize: 256, maxzoom: 14, encoding: "terrarium", attribution: b.terrainAttribution },
          hs: { type: "raster-dem", tiles: [b.terrain], tileSize: 256, maxzoom: 14, encoding: "terrarium" },
        },
        layers: [
          { id: "sat", type: "raster", source: "sat", paint: { "raster-saturation": 0.15, "raster-contrast": 0.08 } },
          { id: "hillshade", type: "hillshade", source: "hs", paint: { "hillshade-exaggeration": 0.35, "hillshade-shadow-color": "#1e293b" } },
        ],
        terrain: { source: "dem", exaggeration: b.exaggeration },
      },
    });
    state.map = map;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    map.addControl(new ResetControl(), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");

    map.on("load", () => {
      if (state.access) {
        map.addSource("access", { type: "image", url: accessUrl(), coordinates: state.access.coordinates });
        map.addLayer({ id: "access", type: "raster", source: "access", paint: { "raster-opacity": 0.55, "raster-fade-duration": 0 } });
      }
      if (state.communeGeo) {
        map.addSource("communes", { type: "geojson", data: state.communeGeo });
        map.addLayer({
          id: "communes-fill", type: "fill", source: "communes", filter: ["==", ["get", "in_pilot"], true],
          paint: {
            "fill-color": ["interpolate", ["linear"], ["get", "beyond"], 0, "#2ea078", 15, "#f0b429", 30, "#e8692e", 50, "#c81e32"],
            "fill-opacity": 0.22,
          },
        });
        map.addLayer({ id: "communes-line", type: "line", source: "communes", paint: { "line-color": "#ffffff", "line-width": 1.3, "line-opacity": 0.85 } });
        map.addLayer({ id: "communes-selected", type: "line", source: "communes", filter: ["==", ["get", "commune_code"], ""], paint: { "line-color": "#22d3ee", "line-width": 3.5 } });
      }
      if (state.facilities) {
        map.addSource("facilities", { type: "geojson", data: state.facilities });
        for (const type of Object.keys(C.facilityTypes)) {
          const img = facilityIcon(type);
          if (img && !map.hasImage?.(`fac-${type}`)) map.addImage(`fac-${type}`, img.data, { pixelRatio: 2 });
        }
        map.addLayer({
          id: "facilities", type: "symbol", source: "facilities", filter: facilityFilter(),
          layout: {
            "icon-image": ["concat", "fac-", ["get", "type"]],
            "icon-size": ["interpolate", ["linear"], ["zoom"], 8, 0.6, 11, 0.85, 14, 1.1],
            "icon-allow-overlap": true, "icon-ignore-placement": true,
          },
        });
      }
      if (state.region && state.region.length) {
        map.addSource("region", { type: "geojson", data: { type: "FeatureCollection", features: state.region.map((v) => ({
          type: "Feature", geometry: { type: "Point", coordinates: [v.lon, v.lat] },
          properties: { code: v.douar_code, conf: v.geolocation_confidence, pop: v.population || 0 } })) } });
        map.addLayer({
          id: "region-douars", type: "circle", source: "region", layout: { visibility: "none" },
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 7, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 1.5, 60, 6], 12, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 4, 60, 14]],
            "circle-color": "#e2e8f0", "circle-opacity": ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.7],
            "circle-stroke-color": "#475569", "circle-stroke-width": 1,
          },
        });
      }
      map.addSource("douars", { type: "geojson", data: geojson() });
      // Zoom must be the top-level input; "add" enlarges the ring around the selected douar.
      const radiusExpr = (add = 0) => ["interpolate", ["linear"], ["zoom"],
        8, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 2.5 + add, 60, 9 + add],
        12, ["interpolate", ["linear"], ["sqrt", ["get", "pop"]], 3, 5 + add, 60, 18 + add]];
      const radius = radiusExpr();
      map.addLayer({
        id: "douars", type: "circle", source: "douars", filter: confFilter(),
        paint: {
          "circle-radius": radius,
          "circle-color": colorExpr(),
          "circle-opacity": ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.95],
          "circle-stroke-color": ["case", ["==", ["get", "conf"], "unlocated"], "#64748b", "#ffffff"],
          "circle-stroke-width": ["case", ["==", ["get", "conf"], "unlocated"], 1.5, 1.6],
        },
      });
      map.addLayer({
        id: "douars-commune", type: "circle", source: "douars", filter: ["==", ["get", "commune"], ""],
        paint: { "circle-radius": radius, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#2563eb", "circle-stroke-width": 2.5 },
      });
      map.addLayer({
        id: "douars-selected", type: "circle", source: "douars", filter: ["==", ["get", "code"], ""],
        paint: { "circle-radius": radiusExpr(6), "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#0f172a", "circle-stroke-width": 3 },
      });
      state.mapReady = true;
      applyLayers();

      const tip = $("#tooltip");
      // Nearest visible douar within 12 px: fallback when the 3D terrain makes
      // queryRenderedFeatures miss the circles.
      const nearestDouar = (point) => {
        let best = null, bestD = 144;
        for (const v of state.villages) {
          if (!visible(v)) continue;
          const p = map.project([v.lon, v.lat]);
          const d = (p.x - point.x) ** 2 + (p.y - point.y) ** 2;
          if (d < bestD) { bestD = d; best = v; }
        }
        return best ? { layer: { id: "douars" }, properties: { code: best.douar_code } } : null;
      };
      const pick = (point) => {
        const layers = ["douars", "region-douars", "facilities", "communes-fill"].filter((l) => map.getLayer(l) && !(l === "region-douars" && state.scope !== "region"));
        const hits = map.queryRenderedFeatures(point, { layers });
        const d = hits.find((f) => f.layer.id === "douars") || nearestDouar(point) || hits.find((f) => f.layer.id === "region-douars");
        if (d) return d;
        for (const l of layers.slice(1)) { const h = hits.find((f) => f.layer.id === l); if (h) return h; }
        return null;
      };
      map.on("mousemove", (e) => {
        const f = pick(e.point);
        if (!f) { map.getCanvas().style.cursor = ""; tip.hidden = true; return; }
        map.getCanvas().style.cursor = f.layer.id === "facilities" ? "default" : "pointer";
        tip.innerHTML = tooltipHTML(f);
        tip.style.left = e.originalEvent.clientX + 14 + "px"; tip.style.top = e.originalEvent.clientY + 14 + "px"; tip.hidden = false;
      });
      map.on("mouseout", () => { tip.hidden = true; });
      map.on("click", (e) => {
        if (state.view === "scen") return;
        const f = pick(e.point); if (!f) return;
        if (f.layer.id === "douars" || f.layer.id === "region-douars") selectDouar(f.properties.code, false);
        else if (f.layer.id === "communes-fill") selectCommune(f.properties.commune_code);
      });
    });
  }

  // Round icons drawn on a canvas (no external sprite needed): white glyph on the type colour.
  const iconCache = {};
  function facilityIcon(type) {
    if (iconCache[type]) return iconCache[type];
    const t = C.facilityTypes[type]; if (!t) return null;
    const S = type === "hospital" ? 56 : type === "health_centre" ? 48 : 40;
    const cv = document.createElement("canvas"); cv.width = cv.height = S;
    const g = cv.getContext("2d"); if (!g) return null;
    const c = S / 2;
    g.fillStyle = "#ffffff"; g.beginPath(); g.arc(c, c, c - 1, 0, 2 * Math.PI); g.fill();
    g.fillStyle = t.color; g.beginPath(); g.arc(c, c, c - 4, 0, 2 * Math.PI); g.fill();
    g.fillStyle = "#ffffff"; g.strokeStyle = "#ffffff"; g.lineCap = "round"; g.lineJoin = "round";
    const u = S / 48;
    if (type === "health_centre") {
      g.fillRect(c - 4 * u, c - 12 * u, 8 * u, 24 * u); g.fillRect(c - 12 * u, c - 4 * u, 24 * u, 8 * u);
    } else if (type === "hospital") {
      g.font = `800 ${24 * u}px Inter, Arial, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("H", c, c + 1 * u);
    } else if (type === "primary_school") {
      g.beginPath(); g.moveTo(c - 14 * u, c - 3 * u); g.lineTo(c, c - 10 * u); g.lineTo(c + 14 * u, c - 3 * u); g.lineTo(c, c + 4 * u); g.closePath(); g.fill();
      g.lineWidth = 3 * u; g.beginPath(); g.moveTo(c - 8 * u, c + 1 * u); g.lineTo(c - 8 * u, c + 8 * u); g.quadraticCurveTo(c, c + 13 * u, c + 8 * u, c + 8 * u); g.lineTo(c + 8 * u, c + 1 * u); g.stroke();
    } else {
      g.lineWidth = 2.6 * u; g.strokeRect(c - 11 * u, c - 9 * u, 22 * u, 18 * u);
      g.beginPath(); g.moveTo(c, c - 9 * u); g.lineTo(c, c + 9 * u); g.stroke();
    }
    return (iconCache[type] = { data: g.getImageData(0, 0, S, S), url: cv.toDataURL() });
  }

  function facilityFilter() {
    const scenGroup = state.scen.type === "health" ? "health" : "schools";
    const types = Object.entries(C.facilityTypes)
      .filter(([k, v]) => state.view === "scen" ? v.group === scenGroup && k !== "college" : state.layers[v.group]).map(([k]) => k);
    return ["in", ["get", "type"], ["literal", types]];
  }

  function tooltipHTML(f) {
    if (f.layer.id === "region-douars") {
      const v = state.byCode.get(f.properties.code);
      return `<div class="tt-k">Douar · ${esc(v.province)}</div><b dir="rtl" lang="ar">${esc(v.douar_name_ar || v.douar_code)}</b><div>${esc(v.commune_name_fr)} · ${fmt(v.population)} hab.</div>
        <div class="s" style="color:#cbd5e1">Hors pilote · estimation M1 : ${fmt(v.m1_pred_winter_min)} min (santé, hiver)</div>`;
    }
    if (f.layer.id === "douars") {
      const v = state.byCode.get(f.properties.code);
      const ind = C.indicators[state.indicator];
      const val = v[indicatorField()];
      return `<div class="tt-k">Douar</div><b dir="rtl" lang="ar">${esc(v.douar_name_ar || v.douar_code)}</b><div>${esc(v.commune_name_fr)} · ${fmt(v.population)} hab.</div>
        <div class="s">${v.level.label} · ${esc(ind.label.toLowerCase())} : ${fmt(val)}${ind.unit === "min" ? " min" : "/100"}</div>`;
    }
    if (f.layer.id === "facilities") {
      const p = f.properties, t = C.facilityTypes[p.type];
      return `<div style="font-weight:700">${esc(p.name || t?.label || p.type)}</div><div>${esc(t?.label || p.type)}</div>
        <div style="color:#94a3b8;font-size:11px">Source : ${esc(p.source || "–")}${p.confidence != null ? ` · confiance ${fmt(100 * p.confidence)} %` : ""}</div>`;
    }
    const s = state.communeByCode.get(f.properties.commune_code);
    if (!s) return `<div style="font-weight:700">${esc(f.properties.commune_name_fr)}</div><div style="color:#94a3b8">Hors pilote rural</div>`;
    return `<div style="font-weight:700">${esc(s.commune_name_fr)}</div><div>${fmt(s.douars)} douars · ${fmt(s.population)} hab.</div>
      <div class="s">${fmt(s.population_beyond_60_winter)} hab. au-delà de ${C.thresholdMin} min · priorité ${s.r1_priority_rank}/${state.communes.length}</div>`;
  }

  function accessUrl() { return `${C.layersBase}access_health_${state.season === "summer" ? "summer" : "winter"}.png`; }
  function applyLayers() {
    if (!state.mapReady) return;
    const m = state.map, vis = (on) => (on ? "visible" : "none");
    if (m.getLayer("access")) {
      m.setLayoutProperty("access", "visibility", vis(state.layers.access));
      const src = m.getSource("access");
      if (src && src.updateImage && src._rifUrl !== accessUrl()) { src.updateImage({ url: accessUrl(), coordinates: state.access.coordinates }); src._rifUrl = accessUrl(); }
    }
    if (m.getLayer("communes-fill")) {
      // When the access surface is shown, the commune fill would colour the same area twice.
      m.setLayoutProperty("communes-fill", "visibility", vis(state.layers.communes && !(state.access && state.layers.access)));
      m.setLayoutProperty("communes-line", "visibility", vis(state.layers.communes));
    }
    if (m.getLayer("facilities")) m.setFilter("facilities", facilityFilter());
  }

  function setScope(scope) {
    state.scope = scope;
    document.querySelectorAll("[data-scope]").forEach((b) => b.classList.toggle("on", b.dataset.scope === scope));
    if (!state.mapReady) return;
    const m = state.map;
    if (m.getLayer("region-douars")) m.setLayoutProperty("region-douars", "visibility", scope === "region" ? "visible" : "none");
    if (scope === "region" && state.region) {
      const pts = [...state.villages, ...state.region];
      const lons = pts.map((p) => p.lon), lats = pts.map((p) => p.lat);
      m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 80, pitch: 35, duration: 1500 });
    } else m.flyTo({ ...C.view, duration: 1300 });
  }

  class ResetControl {
    onAdd(map) {
      this._c = document.createElement("div");
      this._c.className = "maplibregl-ctrl maplibregl-ctrl-group";
      this._c.innerHTML = `<button title="Recentrer sur le pilote" aria-label="Recentrer">⌖</button><button title="Vue 2D / 3D" aria-label="Basculer 2D/3D" style="font-weight:700;font-size:11px">3D</button>`;
      const [reset, dim] = this._c.querySelectorAll("button");
      reset.onclick = () => map.flyTo({ ...C.view, duration: 1200 });
      dim.onclick = () => {
        const flat = map.getPitch() > 5;
        map.setTerrain(flat ? null : { source: "dem", exaggeration: C.basemap.exaggeration });
        map.easeTo({ pitch: flat ? 0 : C.view.pitch, bearing: flat ? 0 : C.view.bearing });
        dim.textContent = flat ? "2D" : "3D";
      };
      return this._c;
    }
    onRemove() { this._c.remove(); }
  }

  function refreshMap() {
    if (!state.mapReady) return;
    const m = state.map;
    m.getSource("douars").setData(geojson());
    m.setPaintProperty("douars", "circle-color", colorExpr());
    m.setFilter("douars", confFilter());
  }
  function updateSelection() {
    if (!state.mapReady) return;
    state.map.setFilter("douars-selected", ["==", ["get", "code"], state.selected || ""]);
    state.map.setFilter("douars-commune", ["==", ["get", "commune"], state.commune || ""]);
    if (state.map.getLayer("communes-selected")) state.map.setFilter("communes-selected", ["==", ["get", "commune_code"], state.commune || ""]);
  }

  // Location pin, shown when a douar is chosen from the search bar.
  let pin = null;
  function showPin(v) {
    if (!state.mapReady || !window.maplibregl.Marker) return;
    removePin();
    const el = document.createElement("div");
    el.className = "pin-anchor"; // MapLibre positions this element: no CSS position/transform on it.
    el.innerHTML = `<div class="pin"><svg width="38" height="50" viewBox="0 0 38 50" aria-hidden="true">
      <path d="M19 49C19 49 3 30 3 18.5A16 16 0 0 1 35 18.5C35 30 19 49 19 49Z" fill="#dc2626" stroke="#fff" stroke-width="3"/>
      <circle cx="19" cy="18.5" r="6.5" fill="#fff"/></svg><span class="pin-pulse"></span></div>`;
    el.title = v.douar_name_ar;
    pin = new maplibregl.Marker({ element: el, anchor: "bottom", opacityWhenCovered: "1" }).setLngLat([v.lon, v.lat]).addTo(state.map);
  }
  function removePin() { if (pin) { pin.remove(); pin = null; } }

  function selectDouar(code, fly = true, withPin = false) {
    const v = state.byCode.get(code); if (!v) return;
    state.selected = code; state.commune = null;
    renderVillageCard(v); updateSelection();
    if (withPin) showPin(v); else removePin();
    if (state.view === "list") {
      document.querySelectorAll("#list tr.sel").forEach((r) => r.classList.remove("sel"));
      const tr = document.querySelector(`#list tr[data-code="${code}"]`);
      if (tr) { tr.classList.add("sel"); tr.scrollIntoView({ block: "nearest" }); }
    }
    if (fly && state.mapReady) state.map.flyTo({ center: [v.lon, v.lat], zoom: 13, pitch: 55, duration: 1600 });
  }
  function selectCommune(code) {
    const c = state.communeByCode.get(code); if (!c) return;
    state.commune = code; state.selected = null; removePin();
    renderCommuneCard(c); updateSelection();
    const pts = state.villages.filter((v) => v.commune_code === code);
    if (state.mapReady && pts.length) {
      const lons = pts.map((p) => p.lon), lats = pts.map((p) => p.lat);
      state.map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
        { padding: { top: 120, bottom: 260, left: 520, right: 400 }, pitch: 50, duration: 1400, maxZoom: 12.5 });
    }
  }

  // ---------- Search ----------
  function search(q) {
    const n = norm(q); if (n.length < 2) return [];
    const communes = state.communes.filter((c) => norm(c.commune_name_fr).includes(n)).slice(0, 4)
      .map((c) => ({ kind: "commune", code: c.commune_code, label: c.commune_name_fr, tag: `commune · ${c.douars} douars` }));
    const pool = state.scope === "region" && state.region ? [...state.villages, ...state.region] : state.villages;
    const douars = pool.filter((v) => norm(v.douar_name_ar).includes(n) || v.douar_code.includes(n))
      .sort((a, b) => (a.isolation_rank ?? 1e9) - (b.isolation_rank ?? 1e9)).slice(0, 8)
      .map((v) => ({ kind: "douar", code: v.douar_code, label: v.douar_name_ar, tag: v.regional ? `${v.commune_name_fr} · ${v.province} · hors pilote` : `${v.commune_name_fr} · ${v.level.label.toLowerCase()}` }));
    return [...communes, ...douars];
  }
  function bindSearch() {
    const input = $("#search"), box = $("#results");
    let items = [], active = -1;
    const draw = () => {
      box.hidden = !items.length;
      box.innerHTML = items.map((it, i) => `<button data-i="${i}" class="${i === active ? "active" : ""}"><span class="${it.kind === "douar" ? "ar" : ""}" ${it.kind === "douar" ? 'dir="rtl"' : ""}>${esc(it.label)}</span><span class="tag">${esc(it.tag)}</span></button>`).join("");
    };
    const pick = (it) => { if (!it) return; items = []; draw(); input.value = ""; it.kind === "douar" ? selectDouar(it.code, true, true) : selectCommune(it.code); };
    input.addEventListener("input", () => { items = search(input.value); active = -1; draw(); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { active = Math.min(items.length - 1, active + 1); draw(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); draw(); e.preventDefault(); }
      else if (e.key === "Enter") pick(items[Math.max(0, active)]);
      else if (e.key === "Escape") { items = []; draw(); }
    });
    box.addEventListener("mousedown", (e) => { const b = e.target.closest("button[data-i]"); if (b) pick(items[+b.dataset.i]); });
    input.addEventListener("blur", () => setTimeout(() => { items = []; draw(); }, 150));
  }

  // ---------- Controls ----------
  function bindControls() {
    const sel = $("#indicator");
    sel.innerHTML = Object.entries(C.indicators).map(([k, v]) => `<option value="${k}">Indicateur : ${v.label}</option>`).join("");
    sel.value = state.indicator;
    sel.addEventListener("change", () => { state.indicator = sel.value; renderLegend(); refreshMap(); });

    document.querySelectorAll("[data-season]").forEach((b) => b.addEventListener("click", () => {
      state.season = b.dataset.season;
      document.querySelectorAll("[data-season]").forEach((x) => x.classList.toggle("on", x === b));
      renderLegend(); refreshMap(); applyLayers();
      if (state.selected) renderVillageCard(state.byCode.get(state.selected));
    }));

    document.querySelectorAll("[data-conf]").forEach((b) => b.addEventListener("click", () => {
      const c = b.dataset.conf;
      if (state.conf.has(c) && state.conf.size === 1) return; // keep at least one
      state.conf.has(c) ? state.conf.delete(c) : state.conf.add(c);
      b.classList.toggle("on", state.conf.has(c));
      renderDist(); refreshMap();
    }));

    document.addEventListener("click", (e) => {
      const t = e.target.closest("[data-toggle]"); if (!t) return;
      if (t.dataset.toggle === "legend") { state.legendOpen = !state.legendOpen; renderLegend(); }
      if (t.dataset.toggle === "dist") { state.distOpen = !state.distOpen; renderDist(); }
    });
    // Keep panels below the top bar, even when it wraps on a narrow screen.
    const placePanels = () => {
      const bar = [...document.querySelectorAll(".top")].find((el) => getComputedStyle(el).display !== "none");
      const b = bar ? bar.getBoundingClientRect().bottom : 6;
      document.documentElement.style.setProperty("--top", `${Math.round(b + 10)}px`);
    };
    placePanels(); window.addEventListener("resize", placePanels);
    state.placePanels = placePanels;
    bindScenarios(); bindList(); bindBrief();

    $("#legend").addEventListener("change", (e) => {
      const k = e.target.dataset && e.target.dataset.layer; if (!k) return;
      state.layers[k] = e.target.checked; renderLegend(); applyLayers();
    });

    $("#card").addEventListener("click", (e) => {
      if (e.target.closest(".close")) closeCard();
      const lc = e.target.closest("[data-list-commune]");
      if (lc) { state.list.commune = lc.dataset.listCommune; switchView("list"); return; }
      const btn = e.target.closest("[data-commune]");
      if (btn) selectCommune(btn.dataset.commune);
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#card").hidden) closeCard(); });
  }

  function showError(msg) { const el = $("#error"); el.innerHTML = msg; el.hidden = false; }

  // ---------- Scenarios (R2) ----------
  const fmtMAD = (n) => (n >= 1e6 ? `${fmt(n / 1e6, n % 1e6 ? 1 : 0)} M MAD` : `${fmt(n)} MAD`);
  async function loadScen(type) {
    if (state.scen.data[type]) return state.scen.data[type];
    const cfg = C.scenarios[type];
    if (state.source === "api" && type === "health") {
      try {
        const list = await fetchJSON(`${C.api.base}/scenarios`);
        const details = await Promise.all(list.plans.map((p) => fetchJSON(`${C.api.base}/scenarios/${encodeURIComponent(p.plan_id)}`)));
        const sites = details.flatMap((d) => (d.sites || []).map((f) => ({ ...f.properties, plan_id: d.plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1] })));
        return (state.scen.data[type] = { plans: list.plans, sites, source: "api" });
      } catch (err) { console.warn("Scénarios API indisponibles, fichiers utilisés :", err); }
    }
    const [pt, st] = await Promise.all([fetchText(cfg.plans), fetchText(cfg.sites)]);
    return (state.scen.data[type] = { plans: parseCSV(pt).map(coerce), sites: parseCSV(st).map(coerce) });
  }

  function scenPlans() {
    if (state.scen.mode === "custom" && state.scen.custom) return state.scen.custom.plans;
    const { type, budget, threshold } = state.scen;
    const d = state.scen.data[type]; if (!d) return [];
    return Object.keys(C.objectives).map((o) => d.plans.find((p) => p.objective === o && p.budget_mad === budget && p.threshold_min === threshold)).filter(Boolean);
  }

  function renderScenControls() {
    const cfg = C.scenarios[state.scen.type];
    $("#scen-budgets").innerHTML = `<span class="lbl">Budget</span>` + cfg.budgets.map((b) => `<button data-budget="${b}" class="${b === state.scen.budget ? "on" : ""}">${fmtMAD(b)}</button>`).join("");
    $("#scen-thresholds").innerHTML = `<span class="lbl">Seuil</span>` + cfg.thresholds.map((t) => `<button data-threshold="${t}" class="${t === state.scen.threshold ? "on" : ""}">${t} min</button>`).join("");
    $("#scen-hyp").textContent = `⚠ Hypothèse : ${cfg.costPerSite}`;
    const live = $("#scen-live");
    live.hidden = !(state.source === "api" && state.scen.type === "health");
    live.classList.toggle("on", state.scen.mode === "custom");
    $("#scen-budgets").classList.toggle("dim", state.scen.mode === "custom");
    $("#scen-thresholds").classList.toggle("dim", state.scen.mode === "custom");
    document.querySelectorAll("[data-stype]").forEach((b) => b.classList.toggle("on", b.dataset.stype === state.scen.type));
  }

  function liveForm() {
    const c = state.scen.custom || {};
    return `<form class="liveform" id="live-form">
      <b>Calcul en direct</b> <span class="muted">(solveur OR-Tools de l'API)</span>
      <label>Budget <input type="number" name="budget" min="1" max="60" step="1" value="${c.budget ? c.budget / 1e6 : 10}"> M MAD</label>
      <label>Seuil <input type="number" name="threshold" min="15" max="240" step="5" value="${c.threshold || 60}"> min</label>
      <label><input type="checkbox" name="hc" ${c.hc ? "checked" : ""}> douars haute confiance seulement</label>
      <button class="btn-sm" type="submit">Calculer les 3 plans</button>
      <button class="ghost" type="button" data-live-off>Revenir aux plans précalculés</button>
      <div class="livemsg" id="live-msg">${state.scen.liveMsg || ""}</div></form>`;
  }

  async function runSolve(budget, threshold, hc) {
    const body = (objective) => JSON.stringify({ budget_mad: budget, threshold_min: threshold, objective, cost_per_site_mad: 4e6,
      max_per_commune: 1, high_confidence_only: hc, time_limit_s: 15 });
    state.scen.liveMsg = "⏳ Calcul en cours (jusqu'à ~15 s par plan)…"; renderScen();
    try {
      const res = await Promise.all(Object.keys(C.objectives).map((o) => fetchJSON(`${C.api.base}/scenarios/solve`,
        { method: "POST", headers: { "Content-Type": "application/json" }, body: body(o) }, 70000)));
      const plans = res.map((r, i) => ({ ...r, plan_id: r.plan_id || `live_${Object.keys(C.objectives)[i]}`, objective: r.objective || Object.keys(C.objectives)[i] }));
      const sites = res.flatMap((r, i) => (r.sites || []).map((f) => ({ ...f.properties, plan_id: plans[i].plan_id, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1] })));
      state.scen.custom = { budget, threshold, hc, plans, sites };
      state.scen.mode = "custom";
      state.scen.liveMsg = `✓ Calculé en direct : ${fmtMAD(budget)}, seuil ${threshold} min${hc ? ", douars haute confiance" : ""}.`;
    } catch (err) {
      state.scen.liveMsg = err.status === 503
        ? "⚠ Le serveur ne peut pas calculer en direct : il lui manque la matrice des temps site → douar (data/interim/chefchaouen_site_douar_times.parquet). Les plans précalculés restent affichés."
        : `⚠ Calcul impossible (${esc(err.message)}). Les plans précalculés restent affichés.`;
      state.scen.mode = "pre";
    }
    renderScenControls(); renderScen();
  }

  function renderScen() {
    const cfg = C.scenarios[state.scen.type];
    const plans = scenPlans();
    if (!plans.length) { $("#scen-plans").innerHTML = `${state.scen.liveOpen ? liveForm() : ""}<div class="note">Aucun scénario pour ces réglages.</div>`; $("#scen-detail").innerHTML = ""; clearSites(); return; }
    const maxR = Math.max(...plans.map((p) => p[cfg.reached] || 0)) || 1;
    const maxV = Math.max(...plans.map((p) => p[cfg.vulnerable] || 0)) || 1;
    const sel = plans.find((p) => p.objective === state.scen.objective) || plans[1] || plans[0];
    state.scen.objective = sel.objective;
    const sameAs = (p) => plans.find((q) => q !== p && q.selected_site_ids === p.selected_site_ids && plans.indexOf(q) < plans.indexOf(p));
    const card = (p) => {
      const o = C.objectives[p.objective], twin = sameAs(p);
      return `<button class="plan${p === sel ? " on" : ""}" data-objective="${p.objective}">
        <div class="ph"><b>${o.label}</b>${p === sel ? '<span class="shown">● sur la carte</span>' : ""}</div>
        <div class="ps">${o.hint}</div>
        <div class="bars"><div><span>Atteints</span><i><em style="width:${100 * (p[cfg.reached] || 0) / maxR}%;background:#2563eb"></em></i></div>
          <div><span>Vulnérables</span><i><em style="width:${100 * (p[cfg.vulnerable] || 0) / maxV}%;background:#db2777"></em></i></div></div>
        <div class="kv"><span>${cfg.people[0].toUpperCase() + cfg.people.slice(1).split(" (")[0]} ${cfg.fem ? "atteintes" : "atteints"}</span><b>+${fmt(p[cfg.reached])}</b></div>
        <div class="kv"><span>dont plus vulnérables</span><b>${p[cfg.vulnerable] ? "+" + fmt(p[cfg.vulnerable]) : "0"}</b></div>
        <div class="kv"><span>Couverture</span><b>+${fmt(p.coverage_gain_pp, 1)} pt</b></div>
        <div class="kv"><span>Coût par ${cfg.people.split(" ")[0].replace(/s$/, "")}</span><b>${fmtMAD(p[cfg.costPer])}</b></div>
        <div class="kv"><span>${fmt(p.sites_selected)} site${p.sites_selected > 1 ? "s" : ""}</span><b>${esc(String(p.selected_communes || "").split(";").join(" · "))}</b></div>
        ${twin ? `<div class="same">Mêmes sites que le plan ${C.objectives[twin.objective].label.toLowerCase()}</div>` : ""}
      </button>`;
    };
    const e = plans.find((p) => p.objective === "efficient"), q = plans.find((p) => p.objective === "equity_first");
    const ppl = cfg.people.split(" (")[0];
    const note = e && q ? `Le plan efficace atteint ${fmt(e[cfg.reached])} ${ppl}, dont ${fmt(e[cfg.vulnerable] || 0)} parmi les plus vulnérables ; le plan équité d'abord en atteint ${fmt(q[cfg.reached])}, dont ${fmt(q[cfg.vulnerable] || 0)} vulnérables.` : "";
    $("#scen-plans").innerHTML = `
      ${state.scen.liveOpen && state.source === "api" && state.scen.type === "health" ? liveForm() : ""}
      <div class="sp-head"><h3>3 plans, 3 compromis · ${cfg.label}</h3><span>Ce n'est pas un classement : le planificateur choisit. Cliquer sur un plan l'affiche sur la carte.</span></div>
      <div class="plans">${plans.map(card).join("")}</div>
      ${note ? `<div class="sp-note">${note}</div>` : ""}`;

    const siteList = state.scen.mode === "custom" && state.scen.custom ? state.scen.custom.sites : state.scen.data[state.scen.type].sites;
    const sites = siteList.filter((s) => s.plan_id === sel.plan_id);
    const thr = `${sel.threshold_min} min${state.scen.type === "health" ? " (hiver)" : ""}`;
    const row = (label, b, a, unit = "", d = 0) => `<div class="r"><span>${label}</span><span class="b">${fmt(b, d)}${unit}</span><span class="ar">→</span><span class="a">${fmt(a, d)}${unit}</span></div>`;
    $("#scen-detail").innerHTML = `
      <h3>Plan ${C.objectives[sel.objective].label.toLowerCase()}${state.scen.mode === "custom" ? ' <span class="livebadge">calcul en direct</span>' : ""}</h3>
      <div class="sub">${fmtMAD(sel.budget_mad)} · seuil ${thr} · ${fmt(sel.sites_selected)} ${sel.sites_selected > 1 ? cfg.label : cfg.one}${sel.status && sel.status !== "OPTIMAL" ? ` · solveur : ${esc(sel.status)}` : ""}</div>
      <div class="ba">
        ${row(`${ppl[0].toUpperCase() + ppl.slice(1)} ${cfg.fem ? "couvertes" : "couverts"}`, sel.coverage_before_pct, sel.coverage_after_pct, " %", 1)}
        ${row(`${ppl[0].toUpperCase() + ppl.slice(1)} au-delà de ${sel.threshold_min} min`, sel[cfg.uncoveredBefore], sel[cfg.uncoveredAfter])}
        ${row("Plus vulnérables couverts", sel.most_vulnerable_before_pct, sel.most_vulnerable_after_pct, " %", 1)}
        ${row("Temps moyen", sel.mean_time_before_min, sel.mean_time_after_min, " min", 1)}
      </div>
      <div class="sl"><h4>Sites proposés</h4>
        ${sites.map((s) => `<button class="s" data-site-lon="${s.lon}" data-site-lat="${s.lat}">⭐<div>${esc(s.commune_name_fr)}<small>site ${esc(s.site_id)} · ${fmtMAD(s.cost_mad)}</small></div></button>`).join("")}
      </div>
      <div class="warnbox">Options sous ce scénario, pas une recommandation fixe. ${state.scen.type === "school" ? "Demande = enfants de moins de 15 ans (approximation de l'âge scolaire). " : ""}Non pris en compte : personnel, foncier, zones inondables, aires protégées.</div>`;
    drawSites(sites);
  }

  let siteMarkers = [];
  function clearSites() { siteMarkers.forEach((m) => m.remove()); siteMarkers = []; }
  function drawSites(sites) {
    clearSites();
    if (!state.mapReady) return;
    const m = state.map;
    if (window.maplibregl.Marker) {
      for (const s of sites) {
        const el = document.createElement("div");
        el.innerHTML = `<div class="site-mk"><svg width="34" height="34" viewBox="-28 -28 56 56"><path d="M0,-26 L7,-8 L26,-8 L11,4 L17,23 L0,12 L-17,23 L-11,4 L-26,-8 L-7,-8Z" fill="#059669" stroke="#fff" stroke-width="4"/></svg><span>${esc(s.commune_name_fr)}</span></div>`;
        siteMarkers.push(new maplibregl.Marker({ element: el, anchor: "top", offset: [0, -17], opacityWhenCovered: "1" }).setLngLat([s.lon, s.lat]).addTo(m));
      }
    }
    if (m.getLayer("communes-selected")) m.setFilter("communes-selected", ["in", ["get", "commune_code"], ["literal", sites.map((s) => s.commune_code)]]);
    if (sites.length) {
      const lons = sites.map((s) => s.lon), lats = sites.map((s) => s.lat), pad = 0.12;
      m.fitBounds([[Math.min(...lons) - pad, Math.min(...lats) - pad], [Math.max(...lons) + pad, Math.max(...lats) + pad]],
        { padding: { top: 110, bottom: 330, left: 300, right: 400 }, pitch: 45, duration: 1300, maxZoom: 11 });
    }
  }

  async function switchView(view) {
    state.view = view;
    for (const v of ["map", "scen", "list", "brief", "method"]) document.body.classList.toggle(`view-${v}`, view === v);
    document.querySelectorAll("[data-view]").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
    $("#tooltip").hidden = true;
    state.placePanels && state.placePanels();
    if (state.mapReady) {
      const m = state.map;
      m.setPaintProperty("douars", "circle-opacity", view === "scen"
        ? ["case", ["==", ["get", "conf"], "unlocated"], 0.12, 0.4]
        : ["case", ["==", ["get", "conf"], "unlocated"], 0.35, 0.95]);
      if (m.getLayer("facilities")) m.setFilter("facilities", facilityFilter());
    }
    if (view === "scen") {
      removePin();
      try { await loadScen(state.scen.type); } catch (err) { showError(`Scénarios introuvables : ${esc(err.message)}`); return; }
      const cfg = C.scenarios[state.scen.type];
      if (state.scen.budget == null) Object.assign(state.scen, cfg.defaults);
      renderScenControls(); renderScen();
    } else {
      clearSites(); updateSelection();
      if (view === "list") renderList();
      if (view === "method") await renderMethod();
      if (view === "brief") {
        try { await loadScen("health"); } catch (err) { showError(`Scénarios introuvables : ${esc(err.message)}`); }
        renderBrief();
      }
      if (state.mapReady && !(view === "list" && state.commune)) state.map.flyTo({ ...C.view, duration: 1200 });
    }
  }

  function bindScenarios() {
    document.querySelectorAll("[data-view]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); switchView(a.dataset.view); }));
    $("#scen-top").addEventListener("click", async (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if (b.dataset.stype && b.dataset.stype !== state.scen.type) {
        state.scen.type = b.dataset.stype;
        try { await loadScen(state.scen.type); } catch (err) { showError(`Scénarios introuvables : ${esc(err.message)}`); return; }
        Object.assign(state.scen, C.scenarios[state.scen.type].defaults);
        if (state.mapReady && state.map.getLayer("facilities")) state.map.setFilter("facilities", facilityFilter());
      }
      if (b.id === "scen-live") { state.scen.liveOpen = !state.scen.liveOpen; renderScen(); return; }
      if (b.dataset.budget || b.dataset.threshold || b.dataset.stype) state.scen.mode = "pre";
      if (b.dataset.budget) state.scen.budget = Number(b.dataset.budget);
      if (b.dataset.threshold) state.scen.threshold = Number(b.dataset.threshold);
      renderScenControls(); renderScen();
    });
    $("#scen-plans").addEventListener("submit", (e) => {
      if (e.target.id !== "live-form") return;
      e.preventDefault();
      const f = new FormData(e.target);
      const budget = Math.round(Number(f.get("budget")) * 1e6), threshold = Math.round(Number(f.get("threshold")));
      if (!(budget > 0) || !(threshold >= 15 && threshold <= 240)) { state.scen.liveMsg = "Budget > 0 et seuil entre 15 et 240 min."; renderScen(); return; }
      runSolve(budget, threshold, f.get("hc") === "on");
    });
    $("#scen-plans").addEventListener("click", (e) => {
      if (e.target.closest("[data-live-off]")) { state.scen.mode = "pre"; state.scen.liveMsg = ""; renderScenControls(); renderScen(); return; }
      const p = e.target.closest("[data-objective]"); if (!p) return;
      state.scen.objective = p.dataset.objective; renderScen();
    });
    $("#scen-detail").addEventListener("click", (e) => {
      const s = e.target.closest("[data-site-lon]"); if (!s || !state.mapReady) return;
      state.map.flyTo({ center: [Number(s.dataset.siteLon), Number(s.dataset.siteLat)], zoom: 12.5, pitch: 55, duration: 1300 });
    });
  }

  // ---------- Douars prioritaires (table) ----------
  const LIST_COLS = [
    { k: "isolation_rank", label: "Rang", num: true },
    { k: "douar_name_ar", label: "Douar" },
    { k: "commune_name_fr", label: "Commune" },
    { k: "population", label: "Hab.", num: true },
    { k: "isolation_score_winter", label: "Score", num: true },
    { k: "time_health_winter_min", label: "Santé ❄", num: true },
    { k: "time_road_winter_min", label: "Route ❄", num: true },
    { k: "geolocation_confidence", label: "Conf." },
  ];
  function listRows() {
    const L = state.list, q = norm(L.q);
    const rows = state.villages.filter((v) =>
      (!L.commune || v.commune_code === L.commune) && (!L.level || v.level.id === L.level) && L.conf.has(v.geolocation_confidence) &&
      (!q || norm(v.douar_name_ar).includes(q) || v.douar_code.includes(q) || norm(v.commune_name_fr).includes(q)));
    const k = L.sort, d = L.dir, confOrder = { high: 0, medium: 1, low: 2 };
    rows.sort((x, y) => {
      let a = x[k], b = y[k];
      if (k === "geolocation_confidence") { a = confOrder[a]; b = confOrder[b]; }
      if (a == null) return 1; if (b == null) return -1;
      return (typeof a === "string" ? a.localeCompare(b, "fr") : a - b) * d;
    });
    return rows;
  }
  function renderList() {
    const L = state.list, rows = listRows();
    const pop = rows.reduce((s, v) => s + (v.population || 0), 0);
    const iso = rows.filter((v) => v.isolated_flag_winter === 1);
    const communeOpts = [...state.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr"))
      .map((c) => `<option value="${esc(c.commune_code)}" ${c.commune_code === L.commune ? "selected" : ""}>${esc(c.commune_name_fr)}</option>`).join("");
    const levelOpts = C.levels.map((l) => `<option value="${l.id}" ${l.id === L.level ? "selected" : ""}>${l.label}</option>`).join("");
    const head = LIST_COLS.map((c) => `<th data-sort="${c.k}" class="${c.num ? "num" : ""}${L.sort === c.k ? " sorted" : ""}">${c.label}${L.sort === c.k ? (L.dir === 1 ? " ▲" : " ▼") : ""}</th>`).join("");
    const body = rows.map((v) => `<tr data-code="${v.douar_code}" class="${v.douar_code === state.selected ? "sel" : ""}${v.geolocation_confidence === "unlocated" ? " low" : ""}">
        <td class="num">${fmt(v.isolation_rank)}</td>
        <td dir="rtl" lang="ar" class="ar">${esc(v.douar_name_ar)}</td>
        <td>${esc(v.commune_name_fr)}</td>
        <td class="num">${fmt(v.population)}</td>
        <td class="num"><span class="lv" style="background:${v.level.color}">${fmt(v.isolation_score_winter)}</span></td>
        <td class="num${v.time_health_winter_min > C.thresholdMin ? " over" : ""}">${fmt(v.time_health_winter_min)}</td>
        <td class="num">${fmt(v.time_road_winter_min)}</td>
        <td><i class="cdot" style="background:${CONF_COLOR[v.geolocation_confidence]}" title="${C.confidenceLabels[v.geolocation_confidence]}"></i></td>
      </tr>`).join("");
    $("#list").innerHTML = `
      <div class="lh"><h3>Douars prioritaires</h3>
        <button class="ghost" data-export>⬇ Exporter CSV</button></div>
      <div class="lf">
        <input type="search" id="list-q" placeholder="Nom, code ou commune…" value="${esc(L.q)}">
        <select id="list-commune"><option value="">Toutes les communes</option>${communeOpts}</select>
        <select id="list-level"><option value="">Tous les niveaux</option>${levelOpts}</select>
        <span class="chips">${["high", "medium", "unlocated"].map((c) => `<button data-lconf="${c}" class="${L.conf.has(c) ? "on" : ""}">${C.confidenceLabels[c]}</button>`).join("")}</span>
      </div>
      <div class="ls"><b>${fmt(rows.length)}</b> douars · ${fmt(pop)} hab. · <b style="color:var(--red)">${fmt(iso.length)}</b> isolés en hiver (${fmt(iso.reduce((s, v) => s + (v.population || 0), 0))} hab.)</div>
      <div class="tw"><table><thead><tr>${head}</tr></thead><tbody>${body || `<tr><td colspan="8" class="empty">Aucun douar ne correspond aux filtres.</td></tr>`}</tbody></table></div>
      <div class="lnote">Score et temps en hiver · rouge = au-delà de ${C.thresholdMin} min · point = confiance de géolocalisation (vert haute, orange moyenne, rouge sans coordonnées) · lignes pâles = non cartographiées.</div>`;
    if (state.mapReady) {
      state.map.setFilter("douars-commune", ["==", ["get", "commune"], L.commune || ""]);
      if (state.map.getLayer("communes-selected")) state.map.setFilter("communes-selected", ["==", ["get", "commune_code"], L.commune || ""]);
      if (L.commune) {
        const pts = state.villages.filter((v) => v.commune_code === L.commune);
        const lons = pts.map((p) => p.lon), lats = pts.map((p) => p.lat);
        state.map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]],
          { padding: { top: 80, bottom: 80, left: listWidth() + 40, right: 380 }, pitch: 45, duration: 1200, maxZoom: 12.5 });
      }
    }
  }
  function listWidth() { const el = $("#list"); return el ? el.getBoundingClientRect().right : 600; }

  function exportList() {
    const rows = listRows();
    const cols = ["isolation_rank", "douar_code", "douar_name_ar", "commune_name_fr", "population", "isolation_score_winter", "isolated_flag_winter",
      "time_health_winter_min", "time_health_summer_min", "time_hospital_winter_min", "time_primary_school_winter_min", "time_road_winter_min", "geolocation_confidence", "lat", "lon"];
    const cell = (x) => { const s = x == null ? "" : String(x); return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
    const csv = "\ufeff" + [cols.join(","), ...rows.map((v) => cols.map((c) => cell(v[c])).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url; a.download = `douars_prioritaires${state.list.commune ? "_" + state.list.commune : ""}.csv`;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function bindList() {
    const el = $("#list");
    el.addEventListener("click", (e) => {
      const th = e.target.closest("th[data-sort]");
      if (th) { const k = th.dataset.sort; state.list.dir = state.list.sort === k ? -state.list.dir : 1; state.list.sort = k; renderList(); return; }
      const cb = e.target.closest("[data-lconf]");
      if (cb) { const c = cb.dataset.lconf, s = state.list.conf; if (s.has(c) && s.size === 1) return; s.has(c) ? s.delete(c) : s.add(c); renderList(); return; }
      if (e.target.closest("[data-export]")) { exportList(); return; }
      const tr = e.target.closest("tr[data-code]");
      if (tr) { selectDouar(tr.dataset.code, true, true); el.querySelectorAll("tr.sel").forEach((r) => r.classList.remove("sel")); tr.classList.add("sel"); }
    });
    el.addEventListener("change", (e) => {
      if (e.target.id === "list-commune") { state.list.commune = e.target.value; renderList(); }
      if (e.target.id === "list-level") { state.list.level = e.target.value; renderList(); }
    });
    let t;
    el.addEventListener("input", (e) => {
      if (e.target.id !== "list-q") return;
      clearTimeout(t);
      t = setTimeout(() => { state.list.q = e.target.value; renderList(); const i = $("#list-q"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 200);
    });
  }

  // ---------- Fiche de synthèse (printable brief) ----------
  const CAVEATS = [
    "Validation sur données uniquement : pas de visite terrain ni d'entretiens.",
    "Temps de trajet calculés par SIG (marche + route, hiver modéré) ; les douars à géolocalisation peu fiable ne suffisent pas pour décider.",
    "Non pris en compte : personnel et équipement, foncier, zones inondables, aires protégées.",
    "Les sites proposés sont des options sous un scénario donné, pas une recommandation fixe.",
  ];
  const ASSUMPTIONS = [
    "Coût : 4 M MAD par centre de santé, 2 M MAD par école (investissement seul, hypothèses).",
    "Seuil de politique : 60 min en hiver jusqu'au centre de santé.",
    "Un nouveau centre couvre toute la demande sous le seuil (pas de limite de capacité).",
  ];

  function miniMap(focus) {
    const W = 380, H = 300, pad = 10;
    const vs = state.villages;
    const lon0 = Math.min(...vs.map((v) => v.lon)), lon1 = Math.max(...vs.map((v) => v.lon));
    const lat0 = Math.min(...vs.map((v) => v.lat)), lat1 = Math.max(...vs.map((v) => v.lat));
    const kx = Math.cos((lat0 + lat1) / 2 * Math.PI / 180);
    const sc = Math.min((W - 2 * pad) / ((lon1 - lon0) * kx), (H - 2 * pad) / (lat1 - lat0));
    const px = (lon) => pad + (lon - lon0) * kx * sc, py = (lat) => H - pad - (lat - lat0) * sc;
    let polys = "";
    if (state.communeGeo) {
      for (const f of state.communeGeo.features) {
        if (!f.properties.in_pilot) continue;
        const d = f.geometry.coordinates.map((poly) => poly.map((ring) => "M" + ring.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join("L") + "Z").join("")).join("");
        const on = focus && f.properties.commune_code === focus;
        polys += `<path d="${d}" fill="${on ? "#dbeafe" : "#f8fafc"}" stroke="${on ? "#2563eb" : "#cbd5e1"}" stroke-width="${on ? 2 : 0.8}"/>`;
      }
    }
    const dots = [...vs].sort((a, b) => a.isolation_score_winter - b.isolation_score_winter).map((v) => {
      const dim = focus && v.commune_code !== focus;
      return `<circle cx="${px(v.lon).toFixed(1)}" cy="${py(v.lat).toFixed(1)}" r="${(1.2 + Math.sqrt(v.population || 0) / 14).toFixed(1)}" fill="${v.level.color}" opacity="${dim ? 0.25 : 0.9}"/>`;
    }).join("");
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Carte des douars par niveau d'isolement">${polys}${dots}</svg>`;
  }

  function renderBrief() {
    const B = state.brief, t = C.thresholdMin;
    const commune = B.commune ? state.communeByCode.get(B.commune) : null;
    const vs = state.villages.filter((v) => !B.commune || v.commune_code === B.commune);
    const pop = vs.reduce((s, v) => s + (v.population || 0), 0) || 1;
    const beyondW = vs.filter((v) => v.time_health_winter_min > t).reduce((s, v) => s + (v.population || 0), 0);
    const beyondS = vs.filter((v) => v.time_health_summer_min > t).reduce((s, v) => s + (v.population || 0), 0);
    const iso = vs.filter((v) => v.isolated_flag_winter === 1);
    const hi = vs.filter((v) => v.geolocation_confidence === "high").length;
    const scope = commune ? `Commune de ${esc(commune.commune_name_fr)}` : "Province de Chefchaouen · 27 communes rurales";
    const today = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

    // Where: top communes (province) or top douars (commune)
    const where = commune
      ? `<table class="bt"><thead><tr><th>Douar</th><th class="num">Hab.</th><th class="num">Santé ❄</th><th class="num">Score</th><th>Conf.</th></tr></thead><tbody>
          ${[...vs].sort((a, b) => a.isolation_rank - b.isolation_rank).slice(0, 8).map((v) => `<tr><td dir="rtl" class="ar">${esc(v.douar_name_ar)}</td><td class="num">${fmt(v.population)}</td>
            <td class="num${v.time_health_winter_min > t ? " over" : ""}">${fmt(v.time_health_winter_min)} min</td><td class="num">${fmt(v.isolation_score_winter)}</td><td>${C.confidenceLabels[v.geolocation_confidence]}</td></tr>`).join("")}</tbody></table>`
      : `<table class="bt"><thead><tr><th>#</th><th>Commune</th><th class="num">Hab. &gt; ${t} min</th><th class="num">Couverts hiver</th><th class="num">Couverts été</th></tr></thead><tbody>
          ${[...state.communes].sort((a, b) => a.r1_priority_rank - b.r1_priority_rank).slice(0, 6).map((c) => `<tr><td>${c.r1_priority_rank}</td><td>${esc(c.commune_name_fr)}</td>
            <td class="num">${fmt(c.population_beyond_60_winter)}</td><td class="num">${fmt(c.pct_covered_60_winter)} %</td><td class="num">${fmt(c.pct_covered_60_summer)} %</td></tr>`).join("")}</tbody></table>`;

    // What to do: health scenario at the current scenario settings (default 8 M / 60 min)
    const d = state.scen.data.health, cfg = C.scenarios.health;
    const budget = state.scen.type === "health" && state.scen.budget ? state.scen.budget : cfg.defaults.budget;
    const thr = state.scen.type === "health" && state.scen.threshold ? state.scen.threshold : cfg.defaults.threshold;
    const plans = d ? Object.keys(C.objectives).map((o) => d.plans.find((p) => p.objective === o && p.budget_mad === budget && p.threshold_min === thr)).filter(Boolean) : [];
    const sitesOf = (p) => d.sites.filter((s) => s.plan_id === p.plan_id);
    const inCommune = commune ? plans.filter((p) => sitesOf(p).some((s) => s.commune_code === commune.commune_code)) : [];
    const what = plans.length ? `
      <table class="bt"><thead><tr><th>Plan</th><th class="num">Personnes atteintes</th><th class="num">dont vulnérables</th><th class="num">Coût / pers.</th><th>Sites</th></tr></thead><tbody>
        ${plans.map((p) => `<tr><td><b>${C.objectives[p.objective].label}</b></td><td class="num">+${fmt(p.people_reached)}</td><td class="num">${p.most_vulnerable_newly_covered ? "+" + fmt(p.most_vulnerable_newly_covered) : "0"}</td>
          <td class="num">${fmtMAD(p.cost_per_person_mad)}</td><td>${esc(String(p.selected_communes).split(";").join(", "))}</td></tr>`).join("")}</tbody></table>
      <p class="bn">Budget ${fmtMAD(budget)}, seuil ${thr} min en hiver, centres de santé. ${commune
        ? (inCommune.length ? `Un site est proposé dans cette commune par le(s) plan(s) : ${inCommune.map((p) => C.objectives[p.objective].label.toLowerCase()).join(", ")}.` : "Aucun des trois plans ne propose de site dans cette commune à ce budget.")
        : "Les trois plans sont un compromis : plus de personnes atteintes, ou plus de personnes vulnérables atteintes. Le choix revient au décideur."}</p>` : `<p class="bn">Scénarios non disponibles.</p>`;

    const communeOpts = [...state.communes].sort((x, y) => x.commune_name_fr.localeCompare(y.commune_name_fr, "fr"))
      .map((c) => `<option value="${esc(c.commune_code)}" ${c.commune_code === B.commune ? "selected" : ""}>${esc(c.commune_name_fr)}</option>`).join("");

    $("#brief").innerHTML = `
      <div class="btools no-print">
        <select id="brief-commune"><option value="">Toute la province (pilote)</option>${communeOpts}</select>
        <button class="btn-sm" data-print>🖨 Imprimer / PDF</button>
      </div>
      <article class="paper">
        <header class="ph1">
          <div><div class="kicker">RifAccess · Fiche de synthèse</div><h1>Accès aux services en milieu rural</h1><div class="scope">${scope}</div></div>
          <div class="meta">${today}<br>Données : contrat v${esc(state.manifest.schema_version)}</div>
        </header>
        <section class="kpis">
          <div><b>${fmt(pop)}</b><span>habitants (ruraux)</span></div>
          <div class="red"><b>${fmt(beyondW)}</b><span>à plus de ${t} min d'un centre de santé en hiver (${fmt(100 * beyondW / pop, 1)} %)</span></div>
          <div><b>${fmt(iso.length)} / ${fmt(vs.length)}</b><span>douars isolés en hiver</span></div>
          <div><b>×${beyondS ? fmt(beyondW / beyondS, 1) : "–"}</b><span>hors seuil : hiver vs été (${fmt(beyondS)})${!B.commune && state.severeSummary ? ` · neige forte : ${fmt(state.severeSummary.pop_beyond_60.severe)}` : ""}</span></div>
        </section>
        <section class="cols">
          <div><h2>Où se trouve l'enclavement</h2>${miniMap(B.commune)}
            <div class="mlg">${C.levels.map((l) => `<span><i style="background:${l.color}"></i>${l.label}</span>`).join("")}</div></div>
          <div><h2>${commune ? "Douars les plus isolés" : "Communes prioritaires (R1)"}</h2>${where}
            ${commune ? `<p class="bn">Priorité R1 : ${commune.r1_priority_rank}/${state.communes.length} · ${fmt(commune.pct_covered_60_winter)} % de la population à moins de ${t} min en hiver, ${fmt(commune.pct_covered_60_summer)} % en été.</p>` : ""}</div>
        </section>
        <section><h2>Que faire : trois options d'investissement</h2>${what}</section>
        <section class="cols small">
          <div><h2>Hypothèses</h2><ul>${ASSUMPTIONS.map((x) => `<li>${x}</li>`).join("")}</ul></div>
          <div><h2>Limites</h2><ul>${CAVEATS.map((x) => `<li>${x}</li>`).join("")}</ul></div>
        </section>
        <footer class="pf">Sources : HCP RGPH 2024, OpenStreetMap, Copernicus DEM 30 m, WorldPop 2024, ERA5. ${fmt(100 * hi / (vs.length || 1))} % des douars de ce périmètre ont une géolocalisation de confiance haute. Outil d'aide à la décision : il explique, le décideur choisit.</footer>
      </article>`;
  }

  function bindBrief() {
    const el = $("#brief");
    el.addEventListener("change", (e) => { if (e.target.id === "brief-commune") { state.brief.commune = e.target.value; renderBrief(); } });
    el.addEventListener("click", (e) => { if (e.target.closest("[data-print]")) window.print(); });
  }

  // ---------- Méthode & limites ----------
  async function loadTables() {
    if (state.tables) return state.tables;
    const get = async (n) => { try { const r = await fetch(C.tablesBase + n); return r.ok ? parseCSV(await r.text()).map(coerce) : null; } catch { return null; } };
    const [m1, rai, thr, rank, cv, eq, imp, dict] = await Promise.all(["desk_m1_by_confidence.csv", "desk_rai_by_confidence.csv", "desk_threshold_sensitivity.csv",
      "desk_rank_stability.csv", "m1_cv_metrics.csv", "desk_equity.csv", "m1_feature_importance.csv", "feature_dictionary.csv"].map(get));
    return (state.tables = { m1, rai, thr, rank, cv, eq, imp, dict });
  }

  // French labels for the M1 features (output/tables/feature_dictionary.csv).
  const FEAT_FR = {
    dist_osm_paved_km: "Distance à une route goudronnée (OSM)", dist_osm_carrossable_km: "Distance à une piste carrossable (OSM)",
    cost_winter_mod_spm: "Difficulté de marche en hiver (relief)", cost_winter_sev_spm: "Difficulté de marche par neige forte",
    cost_summer_spm: "Difficulté de marche en été", commune_area_km2: "Superficie de la commune", elevation_m: "Altitude du douar",
    population_15km: "Population à moins de 15 km", population_10km: "Population à moins de 10 km", population_5km: "Population à moins de 5 km",
    dist_paved_road_km: "Distance à la route goudronnée (déclarée HCP)", dist_carrossable_road_km: "Distance à la piste (déclarée HCP)",
    commune_douar_count: "Nombre de douars de la commune", slope_rise_run: "Pente", slope_pct: "Pente (%)",
    dist_commune_centroid_km: "Distance au centre de la commune", commune_population: "Population de la commune",
    share_under_15: "Part des moins de 15 ans", share_60_plus: "Part des 60 ans et plus", pop_15_plus: "Population de 15 ans et plus",
    confidence_score: "Confiance de géolocalisation", households: "Ménages", population: "Population du douar",
    vulnerability_pct: "Vulnérabilité", walk_speed_summer_kmh: "Vitesse de marche en été",
  };
  const GROUP_FR = { road_osm: "Routes et pistes (OpenStreetMap)", road_hcp: "Routes (déclarations HCP)", terrain: "Relief et difficulté de marche",
    context: "Contexte (commune, population alentour)", population: "Population du douar", confidence: "Qualité de géolocalisation", geolocation: "Qualité de géolocalisation" };

  function importanceSection(T) {
    if (!T.imp || !T.imp.length) return "";
    const grp = {}; (T.dict || []).forEach((d) => { grp[d.feature] = d.group; });
    const byG = {};
    T.imp.forEach((r) => { const g = GROUP_FR[grp[r.feature]] || "Autre"; byG[g] = (byG[g] || 0) + r.importance; });
    const groups = Object.entries(byG).sort((x, y) => y[1] - x[1]);
    const maxG = groups[0][1], top = [...T.imp].sort((x, y) => y.importance - x.importance).slice(0, 8), maxF = top[0].importance;
    const bar = (v, max, color) => `<div class="mbar sm"><i style="width:${100 * v / max}%;background:${color}"></i><b>${fmt(v, 1)} min</b></div>`;
    return `<section><h2>3 bis. Ce qui explique le temps d'accès</h2>
      <p>Pour chaque information donnée au modèle M1, de combien de minutes elle fait bouger la prédiction en moyenne (méthode SHAP, sur ${fmt(T.imp.length)} variables).</p>
      <div class="cols"><div><h3 class="h3">Par famille</h3><div class="gap">${groups.map(([g, v]) => `<div><span>${esc(g)}</span>${bar(v, maxG, "#1e3a8a")}</div>`).join("")}</div></div>
        <div><h3 class="h3">Les 8 variables les plus influentes</h3><div class="gap">${top.map((r) => `<div><span>${esc(FEAT_FR[r.feature] || r.feature)}</span>${bar(r.importance, maxF, "#2563eb")}</div>`).join("")}</div></div></div>
      <p class="bn"><b>À retenir :</b> être loin d'une route ou d'une piste pèse bien plus que l'altitude ou la pente. Désenclaver passe d'abord par le réseau routier. Attention : c'est ce sur quoi le modèle s'appuie, pas une preuve de cause à effet.</p></section>`;
  }

  async function renderMethod() {
    const T = await loadTables();
    const H = state.manifest.headline || {};
    const pct = (x, d = 1) => `${fmt(x, d)} %`;
    const rai = (k) => T.rai && T.rai.find((r) => r.confidence === k);
    const hi = rai("high"), all = rai("all");
    const confN = { high: 0, medium: 0, unlocated: 0 };
    state.villages.forEach((v) => { if (confN[v.geolocation_confidence] != null) confN[v.geolocation_confidence]++; });
    const W = C.method.weights, TH = C.method.thresholds;
    const bar = (v, color) => `<div class="mbar"><i style="width:${Math.max(0, Math.min(100, v))}%;background:${color}"></i><b>${pct(v)}</b></div>`;

    const gap = hi && all ? `
      <div class="gap">
        <div><span>Test classique : « un équipement existe dans le douar »</span>${bar(hi.rai_classic_pct, "#94a3b8")}</div>
        <div><span>À moins de ${C.thresholdMin} min d'un centre de santé, en été</span>${bar(hi.rai_time_summer_pct, "#f0b429")}</div>
        <div><span>À moins de ${C.thresholdMin} min d'un centre de santé, en hiver</span>${bar(hi.rai_time_winter_pct, "#c81e32")}</div>
      </div>
      <p><b>Écart d'isolement = ${fmt(hi.gap_winter_pp, 1)} points</b> (douars à géolocalisation haute confiance, ${fmt(hi.population)} hab.). En incluant tous les douars, l'écart monte à ${fmt(all.gap_winter_pp, 1)} points, mais une partie vient des positions peu fiables : c'est pourquoi le chiffre retenu est ${fmt(hi.gap_winter_pp, 1)}.</p>` : "<p>Table de validation introuvable.</p>";

    const m1 = T.m1 ? `<table class="bt"><thead><tr><th>Douars</th><th class="num">Nombre</th><th class="num">Erreur moyenne</th><th class="num">R²</th><th class="num">Intervalle 80 % respecté</th></tr></thead><tbody>
      ${T.m1.map((r) => `<tr><td>${r.confidence === "all" ? "Tous" : "Confiance " + C.confidenceLabels[r.confidence].toLowerCase()}</td><td class="num">${fmt(r.n)}</td><td class="num${r.confidence === "unlocated" ? " over" : ""}">${fmt(r.mae, 1)} min</td><td class="num">${fmt(r.r2, 2)}</td><td class="num">${pct(100 * r.coverage_80, 0)}</td></tr>`).join("")}</tbody></table>` : "";
    const base = T.cv && T.cv.find((r) => r.model === "baseline_median"), full = T.cv && T.cv.find((r) => r.model === "m1_full_spatial_cv");

    const thr = T.thr ? `<table class="bt"><thead><tr><th>Seuil santé</th><th class="num">Habitants au-delà</th><th class="num">Part de la population</th></tr></thead><tbody>
      ${T.thr.map((r) => `<tr class="${r.health_threshold_min === C.thresholdMin ? "hl" : ""}"><td>${r.health_threshold_min} min</td><td class="num">${fmt(r.pop_over_threshold)}</td><td class="num">${pct(r.pct_over_threshold)}</td></tr>`).join("")}</tbody></table>` : "";

    const rank = T.rank && T.rank[0];
    const eq = T.eq ? `<table class="bt"><thead><tr><th>Groupe de vulnérabilité</th><th class="num">Habitants</th><th class="num">Temps moyen hiver</th><th class="num">À moins de ${C.thresholdMin} min</th></tr></thead><tbody>
      ${T.eq.map((r) => `<tr><td>${esc(String(r.quintile).replace("lowest", "(le moins)").replace("highest", "(le plus)"))}</td><td class="num">${fmt(r.population)}</td><td class="num">${fmt(r.mean_health_winter_min)} min</td><td class="num">${pct(r.coverage_60min_pct, 0)}</td></tr>`).join("")}</tbody></table>` : "";

    $("#method").innerHTML = `
      <article class="paper doc">
        <header class="ph1"><div><div class="kicker">RifAccess · Méthode &amp; limites</div><h1>Comment les chiffres sont calculés, et ce qu'ils ne disent pas</h1>
          <div class="scope">Pilote : province de Chefchaouen · ${fmt(state.villages.length)} douars · validé sur données, pas sur le terrain</div></div></header>

        <section><h2>1. Le message central : la distance n'est pas l'accès</h2>${gap}</section>

        <section><h2>2. La chaîne de calcul</h2>
          <ol class="steps">
            <li><b>Données</b> : douars et population (HCP RGPH 2024), routes et équipements (OpenStreetMap, listes officielles), relief (Copernicus 30 m), population fine (WorldPop 2024), neige et pluie (ERA5).</li>
            <li><b>Géolocalisation</b> : le fichier HCP n'a pas de coordonnées ; les douars localisés portent une confiance haute (${confN.high}) ou moyenne (${confN.medium}) ; ${confN.unlocated} douars restent sans coordonnées et sont exclus de la carte, jamais inventés.</li>
            <li><b>Temps de trajet</b> : marche jusqu'à la route selon la pente (loi de Tobler), puis trajet en voiture sur le réseau routier. En hiver, la marche est 1,5 fois plus lente, davantage au-dessus de 1 200 m.</li>
            <li><b>Score d'isolement (0–100)</b> : combine le temps vers chaque service par rapport à son seuil :
              <table class="bt mini"><thead><tr><th>Service</th><th class="num">Seuil</th><th class="num">Poids</th></tr></thead><tbody>
              ${Object.keys(W).map((k) => `<tr><td>${C.method.labels[k]}</td><td class="num">${TH[k]} min</td><td class="num">${fmt(100 * W[k])} %</td></tr>`).join("")}</tbody></table>
              Un douar est « isolé » s'il est à plus de ${C.thresholdMin} min d'un centre de santé en hiver.</li>
            <li><b>Modèle M1</b> : une régression Ridge estime le temps hivernal là où le calcul SIG est fragile et donne une fourchette à 80 %.</li>
            <li><b>Scénarios</b> : ${fmt(511)} sites candidats (pente ≤ 15 %, route à moins de 2 km, au moins 1 000 habitants à 5 km), puis une optimisation choisit les sites qui couvrent le plus de population sous le seuil, avec trois objectifs : efficace, équilibré, équité d'abord.</li>
          </ol></section>

        <section><h2>3. Qualité du modèle M1</h2>
          <p>Validation croisée par commune (le modèle n'a jamais vu la commune qu'il prédit). Erreur moyenne : <b>${full ? fmt(full.mae, 1) : "–"} min</b>, contre ${base ? fmt(base.mae, 1) : "–"} min pour une estimation naïve.</p>${m1}
          <p class="bn">Les douars sans coordonnées sont exclus du modèle et de la carte. M1 reste un substitut : pour les douars les plus isolés, on garde le temps SIG et son incertitude.</p></section>

        ${importanceSection(T)}

        <section class="cols"><div><h2>4. Sensibilité au seuil</h2>${thr}
          ${state.severeSummary ? `<h2>… et à la saison</h2><table class="bt"><thead><tr><th>Saison</th><th class="num">Habitants à plus de ${C.thresholdMin} min</th></tr></thead><tbody>
            <tr><td>Été</td><td class="num">${fmt(state.severeSummary.pop_beyond_60.summer)}</td></tr>
            <tr class="hl"><td>Hiver modéré (référence)</td><td class="num">${fmt(state.severeSummary.pop_beyond_60.winter)}</td></tr>
            <tr><td>Neige forte</td><td class="num">${fmt(state.severeSummary.pop_beyond_60.severe)}</td></tr></tbody></table>` : ""}<p class="bn">Le seuil de ${C.thresholdMin} min est un choix politique, pas un fait naturel.</p></div>
          <div><h2>5. Stabilité du classement</h2>
            ${rank ? `<p>Entre le classement de tous les douars et celui des seuls douars bien localisés, seuls <b>${rank.top20_overlap_isolation} des 20</b> premiers sont communs (${rank.top50_overlap_isolation} sur 50).</p>` : ""}
            <p class="bn">Une liste publique des « 20 douars les plus isolés » serait trompeuse sans filtre de confiance : c'est pour cela que le tableau des douars propose ce filtre.</p>
            <h2>6. Scénarios</h2>
            <p class="bn">La direction des résultats tient si l'on fait varier le seuil (±15 min), le budget et le coût (±20 %) et les poids de la demande. Les sites exacts, eux, changent avec le scénario : ce sont des options, pas une recommandation fixe.</p></div></section>

        <section><h2>7. Équité</h2>${eq}
          <p class="bn">Le groupe du milieu (Q3) a le plus mauvais accès : cela reflète surtout de petits douars dispersés. L'indicateur de vulnérabilité est un ratio de dépendance (jeunes et âgés), pas une mesure de pauvreté : c'est un signal, pas une conclusion.</p></section>

        <section class="cols small"><div><h2>Hypothèses</h2><ul>${ASSUMPTIONS.map((x) => `<li>${x}</li>`).join("")}</ul></div>
          <div><h2>Limites</h2><ul>${CAVEATS.map((x) => `<li>${x}</li>`).join("")}
            <li>Les données socio-économiques HCP manquent pour 20,7 % des douars.</li>
            <li>Les temps d'été ne sont disponibles que pour le centre de santé dans le contrat actuel.</li></ul></div></section>

        ${state.methodology && state.methodology.licensing_attributions ? `<section class="small"><h2>Licences et attributions (API)</h2><ul>${Object.entries(state.methodology.licensing_attributions).map(([k, v]) => `<li><b>${esc(k)}</b> : ${esc(v)}</li>`).join("")}</ul></section>` : ""}
        <footer class="pf">Source des données de la page : ${state.source === "api" ? "API RifAccess (backend de Taha) et " : ""}output/tables (validation sur données, ${esc(state.manifest.generated_at.slice(0, 10))}), output/handoff (contrat v${esc(state.manifest.schema_version)}), config/parameters.yml. Documents : docs/desk-validation.md, docs/final-report.md, models/m1_village_access/CARD.md.</footer>
      </article>`;
  }

  // ---------- Boot ----------
  async function boot() {
    try {
      await load();
    } catch (err) {
      console.error(err);
      showError(`<b>Impossible de charger les données.</b><br>${esc(err.message)}<br><br>Lance un serveur depuis la racine du dépôt :<br><code>python -m http.server 5173</code><br>puis ouvre <code>http://localhost:5173/dashboard/</code>.`);
      return;
    }
    document.body.classList.add("view-map");
    renderHeadline(); renderLegend(); renderDist();
    bindControls(); bindSearch(); initMap();
    // Open the most isolated high-confidence douar so the card is never empty on first load.
    const first = state.villages.filter((v) => v.geolocation_confidence === "high").sort((a, b) => a.isolation_rank - b.isolation_rank)[0];
    if (first) selectDouar(first.douar_code, false);
  }
  window.RIFACCESS = { state, selectDouar, selectCommune, switchView };
  boot();
})();
