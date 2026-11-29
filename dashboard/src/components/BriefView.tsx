"use client";
// Fiche de synthèse: one printable A4 page for a decision maker (province or one commune).
import Link from "next/link";
import { useEffect, useMemo } from "react";
import { CONFIG } from "@/lib/config";
import { loadScenarios } from "@/lib/data";
import { fmt, fmtHours, fmtMAD, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import { siteFlags } from "@/lib/sites";
import { ASSUMPTIONS, CAVEATS } from "@/lib/texts";
import type { DataBundle, Plan, ScenData, Village } from "@/lib/types";
import MiniMap from "./MiniMap";
import Services from "./Services";
import { plansFor } from "./ScenariosView";

/** Primary-age children (7–12) of a douar; falls back to the primary-age share. */
function primaryAge(v: Village): number {
  const n = v.primary_age_population;
  if (n != null && Number.isFinite(Number(n))) return Number(n);
  return ((v.population || 0) * Number(v.primary_age_share ?? 0)) / 100;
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
  const K = sum(vs.map(primaryAge));
  const near = sum(vs.filter((v) => Number(v.time_primary_school_winter_min) <= thr).map(primaryAge));
  const plans = plansFor(sd, bud, thr);
  const pct = (100 * near) / (K || 1);
  const beyond = K - near;
  const eff = plans.find((p) => p.objective === "efficient"), eq = plans.find((p) => p.objective === "equity_first");
  const maxB = Math.max(...sc.budgets);
  const atMax = sd ? plansFor(sd, maxB, thr) : [];
  const left = atMax.length ? Math.min(...atMax.map((p) => Number(p.uncovered_children_after))) : null;
  const here = commune && sd ? plans.filter((p) => sd.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune)) : [];
  if (!K) return null;
  return (
    <section className="school-b brief-card">
      <div className="brief-card-head">
        <div><h2>Et l&apos;école ?</h2><p>École primaire officielle · seuil {thr} min</p></div>
        <span className="brief-chip">École</span>
      </div>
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
  const hiPct = (100 * hi) / (vs.length || 1);
  const ddv = vs.filter((v) => v.equity_intersection === 1);
  const dd = { n: ddv.length, pop: sum(ddv.map((v) => v.population)) };
  const today = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const generated = data.manifest.generated_at ? new Date(data.manifest.generated_at).toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" }) : null;
  const sourceLabel = data.source === "api" ? "API PostGIS" : "Fichiers handoff";
  const headline = (data.manifest.headline ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const unlocated = Number(headline.r1_douars_unlocated ?? 212);
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);
  const topCommunes = useMemo(() => [...data.communes].sort((a, b) => a.r1_priority_rank - b.r1_priority_rank).slice(0, 6), [data.communes]);
  const topBeyond = sum(topCommunes.map((c) => c.population_beyond_60_winter));

  // School KPI / card, using primary-age children so the province figures match the contract.
  const schoolThreshold = CONFIG.scenarios.school.defaults.threshold;
  const schoolK = sum(vs.map(primaryAge));
  const schoolNear = sum(vs.filter((v) => Number(v.time_primary_school_winter_min) <= schoolThreshold).map(primaryAge));
  const schoolPct = (100 * schoolNear) / (schoolK || 1);
  const schoolBeyond = schoolK - schoolNear;

  // Health scenario at the current scenario settings (default 8 M / 60 min).
  const hc = CONFIG.scenarios.health;
  const budget = scen.type === "health" ? scen.budget : hc.defaults.budget;
  const thr = scen.type === "health" ? scen.threshold : hc.defaults.threshold;
  const d = scen.data.health;
  const plans = plansFor(d, budget, thr);
  const inCommune = commune && d ? plans.filter((p) => d.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune.commune_code)) : [];
  const maxBudget = Math.max(...hc.budgets);
  const atMax = d ? plansFor(d, maxBudget, thr) : [];
  const maxLeft = atMax.length ? Math.min(...atMax.map((p) => Number(p.uncovered_pop_after))) : null;
  const scopeTitle = commune ? `Commune de ${commune.commune_name_fr}` : "Province de Chefchaouen";
  const scopeSub = commune
    ? `${fmt(commune.douars)} douars · ${fmt(pop)} habitants${commune.r1_priority_rank ? ` · priorité R1 ${commune.r1_priority_rank}/${data.communes.length}` : ""}`
    : `${fmt(data.communes.length)} communes rurales · ${fmt(pop)} habitants localisés`;

  return (
    <section className="brief brief-only" id="brief">
      <div className="brief-inner">
        <div className="brief-tools no-print">
          <label>Périmètre
            <select value={focus} onChange={(e) => setState({ brief: { commune: e.target.value } })}>
              <option value="">Toute la province (pilote)</option>
              {communes.map((c) => <option key={c.commune_code} value={c.commune_code}>{c.commune_name_fr}</option>)}
            </select>
          </label>
          <div className="brief-tools-actions">
            <Link href="/douars" className="dash-btn ghost">Douars prioritaires →</Link>
            <button type="button" className="dash-btn" onClick={() => window.print()}>🖨 Imprimer / PDF</button>
          </div>
        </div>

        <article className="paper brief-paper">
          <header className="brief-head brief-card">
            <div className="brief-head-main">
              <div className="kicker">RifAccess · Fiche de synthèse</div>
              <h1>Accès aux services en milieu rural</h1>
              <p className="tagline">« Ils mesurent ce qu&apos;un village a ; nous mesurons ce qu&apos;il lui coûte d&apos;atteindre ce dont il a besoin. »</p>
              <div className="brief-scope"><b>{scopeTitle}</b><span>{scopeSub}</span></div>
            </div>
            <div className="brief-head-side">
              <div className="brief-meta">
                <span>{today}</span>
                <span>Contrat v{data.manifest.schema_version}</span>
                <span className={`src-badge ${data.source}`}>{sourceLabel}</span>
                {generated && <span>Données du {generated}</span>}
                <span>{fmt(data.villages.length)} localisés · {fmt(unlocated)} sans coordonnées</span>
              </div>
              <div className="brief-quality"><b>{fmt(hiPct, 1)} %</b><span>des douars en confiance haute</span></div>
            </div>
          </header>

          <section className="dash-kpis brief-kpis" aria-label="Indicateurs clés">
            <article className="dash-kpi">
              <span className="dash-kpi-l">Population rurale</span>
              <b>{fmt(pop)}</b>
              <small>{commune ? `${fmt(commune.douars)} douars de la commune` : `${fmt(data.communes.length)} communes · population localisée`}</small>
            </article>
            <article className="dash-kpi hot">
              <span className="dash-kpi-l">Plus de {t} min · santé</span>
              <b>{fmt(beyondW)}</b>
              <small>en hiver · {fmt((100 * beyondW) / pop, 1)} % de la population</small>
            </article>
            <article className="dash-kpi">
              <span className="dash-kpi-l">Exposition saisonnière</span>
              <b className="flow season-flow"><span>☀ {fmt(beyondS)}</span><span>❄ {fmt(beyondW)}</span>{severe != null && <span>❄❄ {fmt(severe)}</span>}</b>
              <small>au-delà de {t} min · été, hiver{severe != null ? ", neige forte" : ""}</small>
            </article>
            <article className="dash-kpi">
              <span className="dash-kpi-l">Fardeau d&apos;accès</span>
              <b>{abi > 0 ? fmtHours(abi) : "–"}</b>
              <small>de trajet par an pour atteindre les services (hypothèse)</small>
            </article>
            <article className="dash-kpi warn">
              <span className="dash-kpi-l">École primaire</span>
              <b>{fmt(schoolPct, 1)} %</b>
              <small>{fmt(schoolBeyond)} enfants au-delà de {schoolThreshold} min (hiver)</small>
            </article>
            <article className="dash-kpi hot">
              <span className="dash-kpi-l">Double désavantage</span>
              <b>{fmt(dd.n)} <em>douars</em></b>
              <small>{fmt(dd.pop)} habitants · fort isolement et vulnérabilité</small>
            </article>
          </section>

          <div className="brief-grid">
            <section className="brief-card brief-map-card">
              <div className="brief-card-head">
                <div><h2>Où se trouve l&apos;enclavement</h2><p>Indice EARI · {fmt(vs.length)} douars {commune ? "de la commune" : "localisés"}</p></div>
                <span className="brief-chip">Carte</span>
              </div>
              <MiniMap data={data} focus={focus} onPick={(c) => setState({ brief: { commune: c } })} />
              <div className="mlg">
                <span>EARI 0</span><span className="mlg-grad" /><span>100</span>
                {top20 > 0 && <span><i className="mlg-ring" />{fmt(top20)} douar{top20 > 1 ? "s" : ""} prioritaire{top20 > 1 ? "s" : ""} (top 20 %)</span>}
              </div>
              <p className="brief-map-note">{fmt(unlocated)} douars de la province sans coordonnées ne sont pas cartographiés.</p>
            </section>

            <section className="brief-card brief-prio">
              <div className="brief-card-head">
                <div><h2>{commune ? "Douars les plus isolés" : "Communes prioritaires (R1)"}</h2><p>{commune ? `Rang EARI · ${fmt(vs.length)} douars` : `Classement R1 · ${fmt(data.communes.length)} communes`}</p></div>
                <span className="brief-chip">Priorité</span>
              </div>
              <div className="brief-table-wrap">
                {commune ? (
                  <table className="bt brief-table">
                    <thead><tr><th>Douar</th><th className="num">Hab.</th><th className="num">Santé ❄</th><th className="num">École ❄</th><th className="num">EARI</th><th>Conf.</th></tr></thead>
                    <tbody>
                      {[...vs].sort((a, b) => (a.eari_rank ?? a.isolation_rank ?? 1e9) - (b.eari_rank ?? b.isolation_rank ?? 1e9)).slice(0, 7).map((v) => (
                        <tr key={v.douar_code}>
                          <td dir="rtl" className="ar">{v.equity_intersection === 1 ? "◆ " : ""}{v.douar_name_ar}</td>
                          <td className="num">{fmt(v.population)}</td>
                          <td className={`num${(v.time_health_winter_min as number) > t ? " over" : ""}`}>{fmt(v.time_health_winter_min)} min</td>
                          <td className={`num${(v.time_primary_school_winter_min as number) > schoolThreshold ? " over" : ""}`}>{fmt(v.time_primary_school_winter_min)} min</td>
                          <td className="num">{fmt(v.eari ?? v.isolation_score_winter)}</td>
                          <td>{CONFIG.confidenceLabels[v.geolocation_confidence]}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <table className="bt brief-table">
                    <thead><tr><th>#</th><th>Commune</th><th className="num">Douars</th><th className="num">Hab. &gt; {t} min</th><th className="num">Couv. ❄</th><th className="num">EARI moy.</th><th className="num">◆</th></tr></thead>
                    <tbody>
                      {topCommunes.map((c) => (
                        <tr key={c.commune_code} className="brief-commune-row" tabIndex={0}
                          onClick={() => setState({ brief: { commune: c.commune_code } })}
                          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setState({ brief: { commune: c.commune_code } }); } }}
                          title={`Afficher la fiche de ${c.commune_name_fr}`}>
                          <td>{c.r1_priority_rank}</td>
                          <td>{c.commune_name_fr} <span className="brief-row-arrow">→</span></td>
                          <td className="num">{fmt(c.douars)}</td>
                          <td className="num">{fmt(c.population_beyond_60_winter)}</td>
                          <td className="num">{fmt(c.pct_covered_60_winter)} %</td>
                          <td className="num"><b>{fmt(c.mean_eari)}</b></td>
                          <td className="num">{fmt(c.equity_intersection_douars)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
              {!commune && <p className="brief-prio-summary">Les six communes affichées concentrent <b>{fmt(topBeyond)}</b> habitants au-delà du seuil.</p>}
              <Services vs={vs} />
              {dd.n > 0 && <p className="bn">◆ <b>{fmt(dd.n)} douar{dd.n > 1 ? "s" : ""} ({fmt(dd.pop)} hab.)</b> cumulent forte vulnérabilité et fort isolement (EARI) : le groupe « double désavantage » des scénarios santé.</p>}
              {commune ? (
                <p className="bn">Priorité R1 : {commune.r1_priority_rank}/{data.communes.length} · {fmt(commune.pct_covered_60_winter)} % de la population à moins de {t} min en hiver.</p>
              ) : (
                <p className="bn muted">Cliquez sur une commune pour ouvrir sa fiche.</p>
              )}
            </section>
          </div>

          <section className="brief-card brief-invest">
            <div className="brief-card-head">
              <div><h2>Que faire : trois options d&apos;investissement</h2><p>{fmtMAD(budget)} · seuil {thr} min · centres de santé</p></div>
              <span className="brief-chip">Scénarios</span>
            </div>
            {plans.length ? (
              <>
                <div className="brief-table-wrap">
                  <table className="bt brief-table brief-invest-table">
                    <thead>
                      <tr><th>Plan</th><th className="num">Atteintes</th><th className="num">dont ◆</th><th className="num">Couverture</th><th className="num">Coût / pers.</th><th>Sites</th><th>Terrain</th></tr>
                    </thead>
                    <tbody>
                      {plans.map((p) => (
                        <tr key={p.plan_id}>
                          <td><b>{CONFIG.objectives[p.objective].label}</b><small className="brief-plan-hint">{CONFIG.objectives[p.objective].hint}</small></td>
                          <td className="num">+{fmt(p.people_reached)}</td>
                          <td className="num">{p.most_vulnerable_newly_covered ? `+${fmt(p.most_vulnerable_newly_covered)}` : "0"}</td>
                          <td className="num"><span className="brief-cov">{fmt(p.coverage_before_pct, 1)} <i>→</i> <b>{fmt(p.coverage_after_pct, 1)}</b> %</span><small className="brief-cov-gain">+{fmt(p.coverage_gain_pp, 1)} pts</small></td>
                          <td className="num">{fmtMAD(p.cost_per_person_mad)}</td>
                          <td>{String(p.selected_communes).split(";").join(", ")}</td>
                          <td>{d && <SiteCheck plan={p} d={d} data={data} />}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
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

          <div className="brief-stack">
            <SchoolBlock data={data} vs={vs} commune={commune?.commune_code} sd={scen.data.school} />
            <section className="brief-card brief-notes">
              <div className="brief-card-head">
                <div><h2>Hypothèses &amp; limites</h2><p>Ce que l&apos;outil dit et ne dit pas</p></div>
                <span className="brief-chip">Méthode</span>
              </div>
              <div className="brief-two">
                <div><h3>Hypothèses</h3><ul>{ASSUMPTIONS.map((x) => <li key={x}>{x}</li>)}</ul></div>
                <div><h3>Limites</h3><ul>{CAVEATS.filter((x) => !x.startsWith("Les sites proposés")).map((x) => <li key={x}>{x}</li>)}</ul></div>
              </div>
              <Link href="/method" className="brief-method-link no-print">Méthode &amp; limites →</Link>
            </section>
          </div>

          <footer className="brief-footer">
            <span>Sources : HCP RGPH 2024 · écoles officielles MENPS (151) · OpenStreetMap · Copernicus DEM 30 m · WorldPop 2024 · ERA5.</span>
            <span>{fmt(hiPct, 1)} % des douars de ce périmètre ont une géolocalisation de confiance haute · contrat v{data.manifest.schema_version}{generated ? ` · ${generated}` : ""}.</span>
            <span>Outil d&apos;aide à la décision : il explique, le décideur choisit.</span>
          </footer>
        </article>
      </div>
    </section>
  );
}
