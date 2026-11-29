"use client";
// Fiche de synthèse: one printable A4 page for a decision maker (province or one commune).
import { useEffect, useMemo, useState } from "react";
import { CONFIG } from "@/lib/config";
import { loadScenarios } from "@/lib/data";
import { fmt, fmtMAD, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import { siteFlags } from "@/lib/sites";
import { ASSUMPTIONS, CAVEATS } from "@/lib/texts";
import type { DataBundle, Plan, ScenData, Village } from "@/lib/types";
import { plansFor } from "./ScenariosView";

// EARI colour, same ramp and stops as the main map.
const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
function eariColor(e: number | null | undefined): string {
  if (e == null) return "#cbd5e1";
  const s = CONFIG.indicators.eari.stops, c = CONFIG.rampColors.map(hex);
  for (let i = 0; i < 3; i++) {
    if (e <= s[i + 1] || i === 2) {
      const t = Math.max(0, Math.min(1, (e - s[i]) / (s[i + 1] - s[i])));
      return `rgb(${c[i].map((x, j) => Math.round(x + (c[i + 1][j] - x) * t)).join(",")})`;
    }
  }
  return CONFIG.rampColors[3];
}

/** Access burden in person-hours per year, written short (≈ 6,7 M h / ≈ 120 000 h). */
function fmtHours(h: number): string {
  if (h >= 1e6) return `≈ ${fmt(h / 1e6, 1)} M h`;
  if (h >= 1e4) return `≈ ${fmt(Math.round(h / 1e3) * 1e3)} h`;
  return `≈ ${fmt(Math.round(h / 100) * 100)} h`;
}

/** How many douars have 0…5 essential services within reach (winter, team's service bundle). */
function Services({ vs }: { vs: Village[] }) {
  const known = vs.filter((v) => v.service_bundle != null);
  if (!known.length) return null;
  const n = (f: (b: number) => boolean) => known.filter((v) => f(v.service_bundle as number)).length;
  const parts = [
    { k: "5/5", c: "#2ea078", v: n((b) => b >= 5) },
    { k: "4", c: "#7cbf6b", v: n((b) => b === 4) },
    { k: "3", c: "#f0b429", v: n((b) => b === 3) },
    { k: "1–2", c: "#e8692e", v: n((b) => b === 1 || b === 2) },
    { k: "0", c: "#c81e32", v: n((b) => b <= 0) },
  ].filter((x) => x.v > 0);
  const zero = n((b) => b <= 0);
  return (
    <div className="svc" title="Services essentiels dans leur seuil en hiver : centre de santé, hôpital, école, collège, route (calcul de l'équipe)">
      <div className="svc-t">Services à portée en hiver (sur 5 : santé, hôpital, école, collège, route)</div>
      <div className="svc-bar">
        {parts.map((x) => (
          <div key={x.k} style={{ flexGrow: x.v, background: x.c }} title={`${x.k} service(s) : ${fmt(x.v)} douars`}>
            {(100 * x.v) / known.length >= 7 ? `${x.k} · ${fmt(x.v)}` : ""}
          </div>
        ))}
      </div>
      <div className="svc-n">{zero ? `${fmt(zero)} douar${zero > 1 ? "s" : ""} n'${zero > 1 ? "ont" : "a"} aucun des 5 services à portée` : "Tous les douars ont au moins un service à portée"}</div>
    </div>
  );
}

/** Screening of a plan's proposed sites against the Stage 05c constraints (flood, protected area, forest, river). */
function SiteCheck({ plan, d, data }: { plan: Plan; d: ScenData; data: DataBundle }) {
  const sites = d.sites.filter((s) => s.plan_id === plan.plan_id);
  if (!sites.length || !data.siteConstraints.size) return <span className="muted">–</span>;
  const flags = sites.map((s) => siteFlags(data.siteConstraints.get(String(s.site_id))));
  const warn = flags.filter((f) => f.some((x) => x.level === "warn"));
  const info = [...new Set(flags.flat().filter((x) => x.level === "info").map((x) => x.text.split(" à ")[0]))];
  const clean = sites.length - warn.length;
  if (warn.length) {
    const what = [...new Set(warn.flat().filter((x) => x.level === "warn").map((x) => x.text))].join(", ");
    return <span className="sc-ko" title="À vérifier sur le terrain avant tout projet">⚠ {fmt(warn.length)}/{fmt(sites.length)} : {what}</span>;
  }
  return (
    <span className="sc-ok" title="Hors aire protégée et hors crue de 100 ans (exclues d'office) ; validé sur carte, pas sur le terrain">
      ✓ {fmt(clean)}/{fmt(sites.length)} {info.length ? "éligibles" : "sans contrainte"}{info.length ? <span className="muted"> · {info.join(", ")} à vérifier</span> : null}
    </span>
  );
}

/**
 * "Et l'école ?" — primary-school access (official 151 MENPS schools, contract 1.4.0) and the school scenarios.
 * Province figures come straight from school_plans.csv; the fallback for a single commune uses the
 * routed official-school times in the contract. The current 30-min baseline is 62.6 % / 13,383 children.
 */
function SchoolBlock({ data, vs, commune, sd }: { data: DataBundle; vs: Village[]; commune?: string; sd?: ScenData }) {
  const sc = CONFIG.scenarios.school, thr = sc.defaults.threshold, bud = sc.defaults.budget;
  const all = data.villages.filter((v) => v.share_under_15 != null);
  const fill = sum(all.map((v) => (v.population || 0) * (v.share_under_15 as number))) / (sum(all.map((v) => v.population)) || 1);
  const kids = (v: Village) => ((v.population || 0) * ((v.share_under_15 as number | null) ?? fill)) / 100;
  const K = sum(vs.map(kids));
  const near = sum(vs.filter((v) => (v.time_primary_school_winter_min as number) <= thr).map(kids));
  const plans = plansFor(sd, bud, thr);
  const base = plans[0];
  const pct = !commune && base ? Number(base.coverage_before_pct) : (100 * near) / (K || 1);
  const beyond = !commune && base ? Number(base.uncovered_children_before) : K - near;
  const eff = plans.find((p) => p.objective === "efficient"), eq = plans.find((p) => p.objective === "equity_first");
  const maxB = Math.max(...sc.budgets);
  const atMax = sd ? plansFor(sd, maxB, thr) : [];
  const left = atMax.length ? Math.min(...atMax.map((p) => Number(p.uncovered_children_after))) : null;
  const here = commune && sd ? plans.filter((p) => sd.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune)) : [];
  if (!K) return null;
  return (
    <section className="school-b">
      <h2>Et l&apos;école ?</h2>
      <div className="k3">
        <div><b>{fmt(pct, 1)} %</b><span>des enfants à moins de {thr} min d&apos;une école primaire (hiver)</span></div>
        <div className="red"><b>{fmt(beyond)}</b><span>enfants au-delà de {thr} min</span></div>
        {commune ? (
          <div><b>{here.length ? "Oui" : "Non"}</b><span>{here.length
            ? `site d'école proposé ici à ${fmtMAD(bud)} (plan ${here.map((p) => CONFIG.objectives[p.objective].label.toLowerCase()).join(", ")})`
            : `aucun des trois plans école ne propose de site ici à ${fmtMAD(bud)}`}</span></div>
        ) : (
          <div><b>+{fmt(eff?.children_reached)} / +{fmt(eq?.vulnerable_children_newly_covered)}</b><span>enfants rapprochés à {fmtMAD(bud)} : plan efficace / dont double désavantage, plan équité</span></div>
        )}
      </div>
      {!commune && left != null && <p className="bn">Même à {fmtMAD(maxB)}, <b>{fmt(left)} enfants</b> restent au-delà de {thr} min : il faut aussi du transport scolaire.</p>}
    </section>
  );
}

function MiniMap({ data, focus, onPick }: { data: DataBundle; focus: string; onPick: (code: string) => void }) {
  const [hover, setHover] = useState<string | null>(null);
  const W = 380, H = 300, pad = 10;
  const vs = data.villages.filter((v): v is Village & { lon: number; lat: number } => v.lon != null && v.lat != null);
  const lon0 = Math.min(...vs.map((v) => v.lon)), lon1 = Math.max(...vs.map((v) => v.lon));
  const lat0 = Math.min(...vs.map((v) => v.lat)), lat1 = Math.max(...vs.map((v) => v.lat));
  const kx = Math.cos((((lat0 + lat1) / 2) * Math.PI) / 180);
  const sc = Math.min((W - 2 * pad) / ((lon1 - lon0) * kx), (H - 2 * pad) / (lat1 - lat0));
  const px = (lon: number) => (pad + (lon - lon0) * kx * sc).toFixed(1);
  const py = (lat: number) => (H - pad - (lat - lat0) * sc).toFixed(1);
  const feats = (data.communeGeo?.features ?? []).filter((f) => f.properties.in_pilot);
  const polys = feats.map((f) => {
    const code = String(f.properties.commune_code);
    const coords: number[][][][] = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    const d = coords.map((poly) => poly.map((ring) => "M" + ring.map(([x, y]) => `${px(x)},${py(y)}`).join("L") + "Z").join("")).join("");
    const on = !!focus && code === focus;
    const hv = hover === code && !on;
    return (
      <path key={code} d={d} className="mm-c"
        fill={on ? "#dbeafe" : hv ? "#eef2ff" : "#f8fafc"} stroke={on ? "#2563eb" : hv ? "#93a4c3" : "#cbd5e1"} strokeWidth={on ? 2 : hv ? 1.4 : 0.8}
        onMouseEnter={() => setHover(code)} onMouseLeave={() => setHover((h) => (h === code ? null : h))}
        onClick={() => onPick(on ? "" : code)}>
        <title>{String(f.properties.commune_name_fr)}{on ? " · cliquer pour revenir à la province" : ""}</title>
      </path>
    );
  });
  // The selected commune's outline is drawn again on top so its neighbours do not hide it.
  const top = feats.find((f) => focus && String(f.properties.commune_code) === focus);
  const dots = [...vs].sort((a, b) => (a.eari ?? a.isolation_score_winter ?? 0) - (b.eari ?? b.isolation_score_winter ?? 0)).map((v) => {
    const top20 = v.eari_top20 === 1;
    return (
      <circle key={v.douar_code} cx={px(v.lon)} cy={py(v.lat)} r={(1.2 + Math.sqrt(v.population || 0) / 14).toFixed(1)}
        fill={eariColor(v.eari ?? v.isolation_score_winter)} opacity={focus && v.commune_code !== focus ? 0.22 : 0.92}
        stroke={top20 ? "#0f172a" : "none"} strokeWidth={top20 ? 1.1 : 0} strokeOpacity={focus && v.commune_code !== focus ? 0.3 : 1} />
    );
  });
  const hoverName = hover ? data.communeByCode.get(hover)?.commune_name_fr : null;
  return (
    <div className="mm">
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Carte des douars par indice EARI — cliquer sur une commune pour l'afficher">
        {polys}
        {top && <path d={polys.find((p) => p.key === focus)!.props.d} fill="none" stroke="#2563eb" strokeWidth={2} pointerEvents="none" />}
        <g pointerEvents="none">{dots}</g>
      </svg>
      <div className="mm-hint no-print">{hoverName ? <b>{hoverName}</b> : focus ? "Cliquez à nouveau sur la commune pour revenir à la province" : "Cliquez sur une commune pour afficher sa fiche"}</div>
    </div>
  );
}

export default function BriefView() {
  const data = useUI((s) => s.data)!;
  const focus = useUI((s) => s.brief.commune);
  const scen = useUI((s) => s.scen);
  const t = CONFIG.thresholdMin;

  // The "what to do" block uses the health scenarios; "Et l'école ?" uses the school scenarios.
  useEffect(() => {
    for (const type of ["health", "school"] as const) {
      if (scen.data[type]) continue;
      loadScenarios(type, data.source)
        .then((d) => setState((s) => ({ scen: { ...s.scen, data: { ...s.scen.data, [type]: d } } })))
        .catch((err) => console.warn("Scénarios introuvables :", err));
    }
  }, [scen.data.health, scen.data.school, data.source]);

  const commune = focus ? data.communeByCode.get(focus) : undefined;
  const vs = data.villages.filter((v) => !focus || v.commune_code === focus);
  const pop = sum(vs.map((v) => v.population)) || 1;
  const beyondW = sum(vs.filter((v) => (v.time_health_winter_min as number) > t).map((v) => v.population));
  const beyondS = sum(vs.filter((v) => (v.time_health_summer_min as number) > t).map((v) => v.population));
  const sev = data.severeSummary;
  const severe = !focus && sev ? sev.pop_beyond_60.severe : null;
  const abi = sum(vs.map((v) => v.abi_total));
  const top20 = vs.filter((v) => v.eari_top20 === 1).length;
  const hi = vs.filter((v) => v.geolocation_confidence === "high").length;
  const ddv = vs.filter((v) => v.equity_intersection === 1);
  const dd = { n: ddv.length, pop: sum(ddv.map((v) => v.population)) };
  const today = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);

  // Health scenario at the current scenario settings (default 8 M / 60 min).
  const hc = CONFIG.scenarios.health;
  const budget = scen.type === "health" ? scen.budget : hc.defaults.budget;
  const thr = scen.type === "health" ? scen.threshold : hc.defaults.threshold;
  const d = scen.data.health;
  const plans = plansFor(d, budget, thr);
  const inCommune = commune && d ? plans.filter((p) => d.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune.commune_code)) : [];
  // Best portfolio at the largest budget still leaves people beyond the threshold (team's one-page brief).
  const maxBudget = Math.max(...hc.budgets);
  const atMax = d ? plansFor(d, maxBudget, thr) : [];
  const maxLeft = atMax.length ? Math.min(...atMax.map((p) => Number(p.uncovered_pop_after))) : null;

  return (
    <section className="brief brief-only" id="brief">
      <div className="btools no-print">
        <select value={focus} onChange={(e) => setState({ brief: { commune: e.target.value } })}>
          <option value="">Toute la province (pilote)</option>
          {communes.map((c) => <option key={c.commune_code} value={c.commune_code}>{c.commune_name_fr}</option>)}
        </select>
        <button className="btn-sm" onClick={() => window.print()}>🖨 Imprimer / PDF</button>
      </div>
      <article className="paper">
        <header className="ph1">
          <div>
            <div className="kicker">RifAccess · Fiche de synthèse</div>
            <h1>Accès aux services en milieu rural</h1>
            <div className="tagline">« Ils mesurent ce qu&apos;un village a ; nous mesurons ce qu&apos;il lui coûte d&apos;atteindre ce dont il a besoin. »</div>
            <div className="scope">{commune ? `Commune de ${commune.commune_name_fr}` : "Province de Chefchaouen · 27 communes rurales"}</div>
          </div>
          <div className="meta">{today}<br />Données : contrat v{data.manifest.schema_version}</div>
        </header>
        <section className="kpis">
          <div><b>{fmt(pop)}</b><span>habitants (ruraux)</span></div>
          <div className="red"><b>{fmt(beyondW)}</b><span>à plus de {t} min d&apos;un centre de santé en hiver ({fmt((100 * beyondW) / pop, 1)} %)</span></div>
          <div title="Personnes à plus du seuil d'un centre de santé selon la saison">
            <b className="flow">{fmt(beyondS)}<i>→</i>{fmt(beyondW)}{severe != null && <><i>→</i>{fmt(severe)}</>}</b>
            <span>au-delà de {t} min : été → hiver{severe != null ? " → neige forte" : ""}</span>
          </div>
          <div title="Fardeau d'accès (hypothèse de l'équipe) : temps de trajet cumulé de tous les habitants vers les services sur une année">
            <b>{abi > 0 ? fmtHours(abi) : "–"}</b><span>de trajet par an pour atteindre les services (hypothèse)</span>
          </div>
        </section>
        <section className="cols">
          <div>
            <h2>Où se trouve l&apos;enclavement</h2>
            <MiniMap data={data} focus={focus} onPick={(c) => setState({ brief: { commune: c } })} />
            <div className="mlg">
              <span>EARI 0</span><span className="mlg-grad" /><span>100</span>
              {top20 > 0 && <span><i className="mlg-ring" />{fmt(top20)} douar{top20 > 1 ? "s" : ""} prioritaire{top20 > 1 ? "s" : ""} (top 20 %)</span>}
            </div>
            {/* Under the map (the right-hand table is the taller column) so the sheet stays on one page. */}
            <Services vs={vs} />
          </div>
          <div>
            <h2>{commune ? "Douars les plus isolés" : "Communes prioritaires (R1)"}</h2>
            {commune ? (
              <table className="bt">
                <thead><tr><th>Douar</th><th className="num">Hab.</th><th className="num">Santé ❄</th><th className="num">EARI</th><th>Conf.</th></tr></thead>
                <tbody>
                  {[...vs].sort((a, b) => (a.eari_rank ?? a.isolation_rank ?? 1e9) - (b.eari_rank ?? b.isolation_rank ?? 1e9)).slice(0, 7).map((v) => (
                    <tr key={v.douar_code}>
                      <td dir="rtl" className="ar">{v.equity_intersection === 1 ? "◆ " : ""}{v.douar_name_ar}</td><td className="num">{fmt(v.population)}</td>
                      <td className={`num${(v.time_health_winter_min as number) > t ? " over" : ""}`}>{fmt(v.time_health_winter_min)} min</td>
                      <td className="num">{fmt(v.eari ?? v.isolation_score_winter)}</td><td>{CONFIG.confidenceLabels[v.geolocation_confidence]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <table className="bt">
                <thead><tr><th>#</th><th>Commune</th><th className="num">Hab. &gt; {t} min</th><th className="num" title="Part de la population à moins de 60 min en hiver">Couv. ❄</th><th className="num" title="Part de la population à moins de 60 min en été">Couv. ☀</th><th className="num" title="Indice EARI moyen des douars de la commune (0 = accessible, 100 = très isolé)">EARI moy.</th><th className="num" title="Douars en double désavantage">◆</th></tr></thead>
                <tbody>
                  {[...data.communes].sort((a, b) => a.r1_priority_rank - b.r1_priority_rank).slice(0, 6).map((c) => (
                    <tr key={c.commune_code}>
                      <td>{c.r1_priority_rank}</td><td>{c.commune_name_fr}</td><td className="num">{fmt(c.population_beyond_60_winter)}</td>
                      <td className="num">{fmt(c.pct_covered_60_winter)} %</td><td className="num">{fmt(c.pct_covered_60_summer)} %</td>
                      <td className="num"><b>{fmt(c.mean_eari)}</b></td><td className="num">{fmt(c.equity_intersection_douars)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {dd.n > 0 && <p className="bn">◆ <b>{fmt(dd.n)} douar{dd.n > 1 ? "s" : ""} ({fmt(dd.pop)} hab.)</b> cumulent forte vulnérabilité et fort isolement (EARI) : c&apos;est le groupe « double désavantage » des scénarios santé.</p>}
            {commune && <p className="bn">Priorité R1 : {commune.r1_priority_rank}/{data.communes.length} · {fmt(commune.pct_covered_60_winter)} % de la population à moins de {t} min en hiver, {fmt(commune.pct_covered_60_summer)} % en été.</p>}
          </div>
        </section>
        <section>
          <h2>Que faire : trois options d&apos;investissement</h2>
          {plans.length ? (
            <>
              <table className="bt">
                <thead><tr><th>Plan</th><th className="num" title="Personnes qui passent sous le seuil">Atteintes</th><th className="num" title="dont personnes en double désavantage">dont ◆</th><th className="num">Coût / pers.</th><th>Sites</th><th title="Aires protégées et crue de 100 ans exclues d'office ; forêt, rivière et crue de 500 ans à vérifier">Terrain</th></tr></thead>
                <tbody>
                  {plans.map((p) => (
                    <tr key={p.plan_id}>
                      <td><b>{CONFIG.objectives[p.objective].label}</b></td><td className="num">+{fmt(p.people_reached)}</td>
                      <td className="num">{p.most_vulnerable_newly_covered ? "+" + fmt(p.most_vulnerable_newly_covered) : "0"}</td>
                      <td className="num">{fmtMAD(p.cost_per_person_mad)}</td><td>{String(p.selected_communes).split(";").join(", ")}</td>
                      <td>{d && <SiteCheck plan={p} d={d} data={data} />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="bn">
                Budget {fmtMAD(budget)}, seuil {thr} min (hiver).{" "}
                {commune
                  ? (inCommune.length
                    ? `Un site est proposé dans cette commune par le(s) plan(s) : ${inCommune.map((p) => CONFIG.objectives[p.objective].label.toLowerCase()).join(", ")}.`
                    : "Aucun des trois plans ne propose de site dans cette commune à ce budget.")
                  : "Trois compromis entre nombre de personnes atteintes et double désavantage : le choix revient au décideur."}
                {!commune && maxLeft != null && <> À {fmtMAD(maxBudget)}, <b>{fmt(maxLeft)} personnes</b> restent au-delà de {thr} min : il faut aussi des services mobiles et du transport.</>}
              </p>
            </>
          ) : <p className="bn">{d ? "Scénarios non disponibles." : "Chargement des scénarios…"}</p>}
        </section>
        <SchoolBlock data={data} vs={vs} commune={commune?.commune_code} sd={scen.data.school} />
        <section className="cols small">
          <div><h2>Hypothèses</h2><ul>{ASSUMPTIONS.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h2>Limites</h2><ul>{CAVEATS.filter((x) => !x.startsWith("Les sites proposés")).map((x) => <li key={x}>{x}</li>)}</ul></div>
        </section>
        <footer className="pf">
          Sources : HCP RGPH 2024, écoles officielles MENPS (151), OpenStreetMap, Copernicus DEM 30 m, WorldPop 2024, ERA5. {fmt((100 * hi) / (vs.length || 1))} % des douars de ce périmètre ont une géolocalisation de confiance haute. Outil d&apos;aide à la décision : il explique, le décideur choisit.
        </footer>
      </article>
    </section>
  );
}
