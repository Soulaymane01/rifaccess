"use client";
// Scénarios d'investissement (R2): three plans = three trade-offs, never a ranking.
import type { FormEvent } from "react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CONFIG, type Objective, type ScenType } from "@/lib/config";
import { HttpError, loadScenarios, solveLive } from "@/lib/data";
import { fmt, fmtMAD } from "@/lib/format";
import { flyTo, flyToSites, setState, useUI, type UIState } from "@/lib/store";
import { SITE_COLORS, siteFlags } from "@/lib/sites";
import type { Plan, Row, ScenData } from "@/lib/types";
import { DockIcon, type DockIconName } from "./icons";
import DockAssistant from "./DockAssistant";
import MapTools from "./MapTools";

const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

/** Screening flags of a proposed site (Stage 05c). */
function SiteFlags({ k }: { k?: Row }) {
  if (!k) return null;
  const flags = siteFlags(k);
  if (!flags.length) return <span className="sflags"><span className="ok" title="Aucune contrainte repérée (parc, forêt, rivière, crue)">✓ aucune contrainte repérée</span></span>;
  return <span className="sflags">{flags.map((f) => <span key={f.text} className={f.level} title={f.hint}>{f.text}</span>)}</span>;
}

/** Before → after line in the plan detail. */
const Row = ({ label, b, a, unit = "", d = 0 }: { label: string; b: unknown; a: unknown; unit?: string; d?: number }) => (
  <div className="r"><span>{label}</span><span className="b">{fmt(b, d)}{unit}</span><span className="ar">→</span><span className="a">{fmt(a, d)}{unit}</span></div>
);

/** The 3 plans (one per objective) for the current settings, precomputed or live. */
export function plansFor(d: ScenData | undefined, budget: number, threshold: number): Plan[] {
  if (!d) return [];
  return (Object.keys(CONFIG.objectives) as Objective[])
    .map((o) => d.plans.find((p) => p.objective === o && p.budget_mad === budget && p.threshold_min === threshold))
    .filter((p): p is Plan => !!p);
}

function LiveForm({ scen }: { scen: UIState["scen"] }) {
  const c = scen.live;
  const [budget, setBudget] = useState(c ? c.budget / 1e6 : 10);
  const [threshold, setThreshold] = useState(c ? c.threshold : 60);
  const [hc, setHc] = useState(c ? c.hc : false);
  const setScen = (p: Partial<UIState["scen"]>) => setState((s) => ({ scen: { ...s.scen, ...p } }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const b = Math.round(budget * 1e6), t = Math.round(threshold);
    if (!(b > 0) || !(t >= 15 && t <= 240)) { setScen({ liveMsg: "Budget > 0 et seuil entre 15 et 240 min." }); return; }
    setScen({ liveMsg: "⏳ Calcul en cours (jusqu'à ~15 s par plan)…", loading: true });
    try {
      const res = await solveLive(b, t, hc, scen.province);
      setScen({ live: { ...res, budget: b, threshold: t, hc }, mode: "live", loading: false,
        liveMsg: `✓ Calculé en direct : ${fmtMAD(b)}, seuil ${t} min${hc ? ", douars haute confiance" : ""}.` });
    } catch (err) {
      const status = err instanceof HttpError ? err.status : 0;
      setScen({ mode: "pre", loading: false, liveMsg: status === 503
        ? `⚠ Le serveur ne peut pas calculer en direct pour ${scen.province} : la matrice des temps site → douar de cette province est absente. Les plans précalculés restent affichés.`
        : `⚠ Calcul impossible (${(err as Error).message}). Les plans précalculés restent affichés.` });
    }
  };

  return (
    <form className="liveform" onSubmit={submit}>
      <b>Calcul en direct</b> <span className="muted">(solveur OR-Tools de l&apos;API)</span>
      <label>Budget <input type="number" min={1} max={60} step={1} value={budget} onChange={(e) => setBudget(Number(e.target.value))} /> M MAD</label>
      <label>Seuil <input type="number" min={15} max={240} step={5} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} /> min</label>
      <label><input type="checkbox" checked={hc} onChange={(e) => setHc(e.target.checked)} /> douars haute confiance seulement</label>
      <button className="btn-sm" type="submit" disabled={scen.loading}>Calculer les 3 plans</button>
      <button className="ghost" type="button" onClick={() => setScen({ mode: "pre", liveMsg: "" })}>Revenir aux plans précalculés</button>
      <div className="livemsg">{scen.liveMsg}</div>
    </form>
  );
}

type ScenarioTab = "scenario" | "sites" | "hypotheses" | "map" | "assistant";
const SCEN_TABS: Array<{ id: ScenarioTab; label: string; icon: DockIconName }> = [
  { id: "scenario", label: "Scénario", icon: "scenario" },
  { id: "sites", label: "Sites", icon: "sites" },
  { id: "hypotheses", label: "Hypothèses", icon: "info" },
  { id: "map", label: "Carte", icon: "display" },
  { id: "assistant", label: "Assistant", icon: "assistant" },
];

export default function ScenariosView() {
  const data = useUI((s) => s.data)!;
  const scen = useUI((s) => s.scen);
  const [error, setError] = useState<string | null>(null);
  const [dockOpen, setDockOpen] = useState(() => typeof window === "undefined" || window.innerWidth >= 1100);
  const [dockTab, setDockTab] = useState<ScenarioTab>("scenario");
  const cfg = CONFIG.scenarios[scen.type];
  const setScen = (p: Partial<UIState["scen"]>) => setState((s) => ({ scen: { ...s.scen, ...p } }));
  const canLive = data.source === "api" && scen.type === "health";

  // Load the plans of the selected equipment type and province.
  useEffect(() => {
    if (scen.data[scen.type]?.province === scen.province) return;
    let alive = true;
    setError(null);
    loadScenarios(scen.type, data.source, scen.province)
      .then((d) => { if (alive) setState((s) => ({ scen: { ...s.scen, data: { ...s.scen.data, [scen.type]: d } } })); })
      .catch((err: Error) => alive && setError(`Scénarios introuvables : ${err.message}`));
    return () => { alive = false; };
  }, [scen.type, scen.province, data.source]); // eslint-disable-line react-hooks/exhaustive-deps

  // Let the map controls step aside when the sidebar is open.
  useEffect(() => {
    document.body.classList.toggle("dock-open", dockOpen);
    return () => document.body.classList.remove("dock-open");
  }, [dockOpen]);

  const live = scen.mode === "live" && scen.live && scen.type === "health" && scen.live.province === scen.province ? scen.live : null;
  const scenData = scen.data[scen.type]?.province === scen.province ? scen.data[scen.type] : undefined;
  const plans = live ? live.plans : plansFor(scenData, scen.budget, scen.threshold);
  const sel = plans.find((p) => p.objective === scen.objective) || plans[1] || plans[0];
  const siteList = live ? live.sites : scenData?.sites ?? [];
  const sites = sel ? siteList.filter((s) => s.plan_id === sel.plan_id) : [];
  const selectedSite = sites.find((s) => s.site_id === scen.selectedSite);
  const selectedConstraint = selectedSite
    ? (data.siteConstraints.get(`${selectedSite.province}:${selectedSite.site_id}`) ?? data.siteConstraints.get(String(selectedSite.site_id)) ?? selectedSite)
    : undefined;
  const provinceCandidates = (() => {
    const seen = new Set<string>();
    const rows: Row[] = [];
    for (const k of data.siteConstraints.values()) {
      if (k.province && k.province !== scen.province) continue;
      const key = `${k.province ?? ""}:${k.site_id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      rows.push(k);
    }
    return rows;
  })();
  const selectedIndex = selectedSite ? sites.findIndex((s) => s.site_id === selectedSite.site_id) : -1;
  const siteKey = sites.map((s) => s.site_id).join("|") + (sel?.plan_id ?? "");

  // Selecting a star on the map opens the Sites tab and jumps to its card.
  useEffect(() => {
    if (!scen.selectedSite) return;
    setDockOpen(true);
    setDockTab("sites");
    requestAnimationFrame(() => document.querySelector<HTMLElement>(".scen-dock .dock-body")?.scrollTo({ top: 0, behavior: "smooth" }));
  }, [scen.selectedSite]);

  // A site that is no longer part of the selected plan cannot stay selected.
  useEffect(() => {
    if (scen.selectedSite && !sites.some((s) => s.site_id === scen.selectedSite)) setScen({ selectedSite: null });
  }, [sites, scen.selectedSite]); // eslint-disable-line react-hooks/exhaustive-deps

  // Draw the selected plan's sites on the map and frame them. Keep the sites
  // left of the scenario dock when it is open on a wide screen.
  useEffect(() => {
    setState({ sites });
    const mobile = typeof window !== "undefined" && (window.innerWidth < 700 || (window.innerWidth <= 950 && window.innerHeight <= 520));
    const wideDock = dockOpen && (typeof window === "undefined" || window.innerWidth >= 1100);
    // On phones the desktop left padding (for the old left panel) leaves no
    // room for the map and makes fitBounds zoom out to Europe/Atlantic scale.
    flyToSites(sites, mobile
      ? { top: 90, bottom: dockOpen ? Math.round(Math.min(400, window.innerHeight * 0.48)) : 90, left: 24, right: 24 }
      : wideDock
        ? { top: 90, bottom: 80, left: 300, right: 480 }
        : { top: 90, bottom: 80, left: 300, right: 80 });
  }, [siteKey, dockOpen]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setState({ sites: [] }), []);

  const setType = (type: ScenType) => {
    if (type === scen.type) return;
    setScen({ type, ...CONFIG.scenarios[type].defaults, mode: "pre", selectedSite: null });
  };

  const chooseTab = (tab: ScenarioTab) => {
    if (tab === dockTab && dockOpen) { setDockOpen(false); return; }
    setDockTab(tab);
    setDockOpen(true);
  };
  const openTab = (tab: ScenarioTab) => { setDockTab(tab); setDockOpen(true); };

  const ppl = cfg.people.split(" (")[0];
  const twinOf = (p: Plan) => plans.find((q) => q !== p && q.selected_site_ids === p.selected_site_ids && plans.indexOf(q) < plans.indexOf(p));
  const thr = `${sel?.threshold_min ?? scen.threshold} min (hiver)`;
  const twins = plans.map((p) => [p, twinOf(p)] as const).filter((x): x is readonly [Plan, Plan] => !!x[1]);
  const distinct = plans.length - twins.length;
  const groups = [...plans.reduce((m, p) => m.set(String(p.selected_site_ids), [...(m.get(String(p.selected_site_ids)) || []), p]), new Map<string, Plan[]>()).values()]
    .filter((g) => g.length > 1)
    .map((g) => g.map((p, i) => (i ? CONFIG.objectives[p.objective].label.toLowerCase() : CONFIG.objectives[p.objective].label)))
    .map((n) => (n.length > 1 ? `${n.slice(0, -1).join(", ")} et ${n[n.length - 1]}` : n[0]));
  const hint = !sel ? "" : twins.length
    ? (distinct === 1
      ? `À ce réglage, les ${plans.length} plans choisissent les mêmes sites : il n'y a pas de compromis à faire`
      : `${distinct} options différentes à ce réglage · ${groups.join(" ; ")} choisissent les mêmes sites`)
    : `${plans.length} plans, ${plans.length} compromis · ${cfg.label} — pas un classement : le planificateur choisit`;
  const warn = `Options sous ce scénario, pas une recommandation fixe. ${scen.type === "school" ? "Demande = enfants de 7–12 ans (HCP), allouée aux douars. " : ""}`
    + "Contraintes (étape 05c) : les sites en aire protégée (OSM) ou en zone inondable de 100 ans (JRC) sont exclus d'office ; forêt, rivière à moins de 100 m et crue de 500 ans sont des signaux à vérifier sur le terrain. "
    + `Non pris en compte : personnel, foncier. Hypothèse de coût : ${cfg.costPerSite}.`;
  const vulLabel = scen.type === "health" ? "double désavantage" : "enfants en double désavantage";
  const vulRow = scen.type === "health" ? "Double désavantage couvert" : "Enfants en double désavantage couverts";
  const shownBudget = live?.budget ?? scen.budget;
  const shownThreshold = live?.threshold ?? scen.threshold;

  const clickPlan = (p: Plan) => {
    if (p === sel && scen.planOpen) setScen({ planOpen: false });
    else setScen({ objective: p.objective, planOpen: true });
  };

  return (
    <aside className={`map-dock scen-dock${dockOpen ? " open" : ""}`} aria-label="Panneau des scénarios">
      <div className="dock-rail" role="tablist" aria-orientation="vertical" aria-label="Sections des scénarios">
        {SCEN_TABS.map((tab) => (
          <button
            key={tab.id}
            id={`scen-tab-${tab.id}`}
            type="button"
            role="tab"
            className={`dock-tab${dockOpen && dockTab === tab.id ? " on" : ""}`}
            aria-selected={dockOpen && dockTab === tab.id}
            aria-controls="scen-dock-panel"
            aria-label={tab.label}
            title={tab.label}
            onClick={() => chooseTab(tab.id)}
          >
            <DockIcon name={tab.icon} />
            <span className="dock-tab-label" aria-hidden="true">{tab.label}</span>
            <span className="dock-tip">{tab.label}</span>
          </button>
        ))}
      </div>

      {dockOpen && (
        <section className="dock-panel" id="scen-dock-panel" role="tabpanel" aria-labelledby={`scen-tab-${dockTab}`}>
          <header className="dock-head">
            <div className="dock-head-text">
              <h2>{dockTab === "assistant" ? "Assistant" : "Scénarios"}</h2>
              <p>{dockTab === "assistant" ? "Copilote, missions et raccourcis" : `${scen.province} · ${cfg.label} · ${fmtMAD(shownBudget)} · seuil ${shownThreshold} min${live ? " · calcul direct" : ""}`}</p>
            </div>
            <div className="dock-head-btns">
              <button type="button" className="dock-collapse" title="Réduire le panneau" aria-label="Réduire le panneau" onClick={() => setDockOpen(false)}>›</button>
            </div>
          </header>

          <div className="dock-body">
            {dockTab === "scenario" && (
              <div className="sd-scenario">
                <div className="sd-field">
                  <span className="sd-lbl">Province</span>
                  <select className="sd-select" value={scen.province} onChange={(e) => setScen({ province: e.target.value, data: {}, mode: "pre", live: null, selectedSite: null })} aria-label="Province du scénario">
                    {data.provinces.map((p) => <option key={p.province} value={p.province}>{p.province}</option>)}
                  </select>
                </div>
                <div className="sd-field">
                  <span className="sd-lbl">Équipement</span>
                  <div className="sd-seg" role="group" aria-label="Équipement">
                    <button type="button" className={scen.type === "health" ? "on" : ""} onClick={() => setType("health")}>🏥 Centre de santé</button>
                    <button type="button" className={scen.type === "school" ? "on" : ""} onClick={() => setType("school")}>🏫 École</button>
                  </div>
                </div>
                <div className={`sd-field${live ? " dim" : ""}`}>
                  <span className="sd-lbl">Budget</span>
                  <div className="sd-chips" role="group" aria-label="Budget">
                    {cfg.budgets.map((b) => <button type="button" key={b} className={b === scen.budget ? "on" : ""} onClick={() => setScen({ budget: b, mode: "pre", selectedSite: null })}>{fmtMAD(b)}</button>)}
                  </div>
                </div>
                <div className={`sd-field${live ? " dim" : ""}`}>
                  <span className="sd-lbl">Seuil</span>
                  <div className="sd-chips" role="group" aria-label="Seuil">
                    {cfg.thresholds.map((t) => <button type="button" key={t} className={t === scen.threshold ? "on" : ""} onClick={() => setScen({ threshold: t, mode: "pre", selectedSite: null })}>{t} min</button>)}
                  </div>
                </div>
                <p className="sd-hyp">⚠ Hypothèse : {cfg.costPerSite}</p>

                {error ? <div className="sd-error">{error}</div> : !sel ? (
                  <div className="sd-empty">{scenData ? "Aucun scénario pour ces réglages." : "Chargement des scénarios…"}</div>
                ) : (
                  <>
                    <div className={`sd-hint${twins.length ? " twins" : ""}`}>{hint}</div>
                    <div className="sd-plans">
                      {plans.map((p) => {
                        const o = CONFIG.objectives[p.objective], on = p === sel, open = on && scen.planOpen, twin = twinOf(p);
                        const vul = p[cfg.vulnerable] ? `+${fmt(p[cfg.vulnerable])}` : "0";
                        return (
                          <article key={p.plan_id} className={`sd-plan${on ? " on" : ""}${open ? " open" : ""}`}>
                            <button type="button" className="sd-plan-head" aria-expanded={open} onClick={() => clickPlan(p)}>
                              <span className="sd-plan-top">
                                <b>{o.label}</b>
                                {live && on && <span className="livebadge">direct</span>}
                                {twin && <span className="twin-tag">= {CONFIG.objectives[twin.objective].label}</span>}
                                <span className="sd-plan-chev">{open ? "▾" : "▸"}</span>
                              </span>
                              <span className="sd-plan-metrics">
                                <span>👥 <b>+{fmt(p[cfg.reached])}</b> {ppl}</span>
                                <span title={`dont ${vulLabel}${scen.type === "health" ? " (vulnérables et très isolés, EARI)" : " (beaucoup d'enfants et école très loin, EARI école : 35 douars, 1 653 enfants)"}`}>❤ <b>{vul}</b></span>
                              </span>
                            </button>
                            {open && (
                              <div className="sd-plan-body">
                                <div className="sd-plan-sub">{o.hint} · {fmtMAD(p.budget_mad)} · seuil {thr} · {fmt(p.sites_selected)} {p.sites_selected > 1 ? cfg.label : cfg.one}
                                  {p.status && p.status !== "OPTIMAL" ? ` · solveur : ${p.status}` : ""}
                                </div>
                                <div className="ba">
                                  <Row label={`${cap(ppl)} ${cfg.fem ? "couvertes" : "couverts"}`} b={p.coverage_before_pct} a={p.coverage_after_pct} unit=" %" d={1} />
                                  <Row label={`Au-delà de ${p.threshold_min} min`} b={p[cfg.uncoveredBefore]} a={p[cfg.uncoveredAfter]} />
                                  <Row label={vulRow} b={p.most_vulnerable_before_pct} a={p.most_vulnerable_after_pct} unit=" %" d={1} />
                                  <Row label="Temps moyen" b={p.mean_time_before_min} a={p.mean_time_after_min} unit=" min" d={1} />
                                </div>
                                <div className="kv1"><span>Coût par {cfg.people.split(" ")[0].replace(/s$/, "")}</span><b>{fmtMAD(p[cfg.costPer])}</b></div>
                                {twin && <div className="same">Mêmes sites que le plan {CONFIG.objectives[twin.objective].label.toLowerCase()}</div>}
                                <button type="button" className="sd-linkbtn" onClick={() => openTab("sites")}>Voir les {fmt(p.sites_selected)} sites →</button>
                                <div className="plan-warn">Options à vérifier sur le terrain <span className="info" tabIndex={0} title={warn} aria-label={warn}>ⓘ</span></div>
                              </div>
                            )}
                          </article>
                        );
                      })}
                    </div>
                  </>
                )}

                {canLive && (
                  <details className="sd-live">
                    <summary>⚙ Calcul en direct</summary>
                    <LiveForm scen={scen} />
                  </details>
                )}
              </div>
            )}

            {dockTab === "sites" && (
              <div className="sd-sites">
                {selectedSite && (
                  <section className="sd-site-detail" aria-label={`Détail du site ${selectedSite.site_id}`}>
                    <div className="sd-site-detail-head">
                      <div>
                        <b><span className="sd-star">★</span> {selectedSite.commune_name_fr}</b>
                        <small>Site {selectedSite.site_id} · {selectedIndex + 1}/{sites.length} du plan</small>
                      </div>
                      <button type="button" className="sd-site-detail-close" aria-label="Fermer la fiche du site" onClick={() => setScen({ selectedSite: null })}>✕</button>
                    </div>
                    <p className="sd-site-detail-sub">{cfg.one} · {sel ? `${CONFIG.objectives[sel.objective].label} · ${fmtMAD(sel.budget_mad)} · ${sel.threshold_min} min` : "plan sélectionné"}</p>
                    <div className="sd-site-detail-kv"><span>Commune</span><b>{selectedSite.commune_name_fr} <small>({selectedSite.commune_code})</small></b></div>
                    <div className="sd-site-detail-kv"><span>Coût du site</span><b>{fmtMAD(selectedSite.cost_mad)}</b></div>
                    <div className="sd-site-detail-kv"><span>Coordonnées</span><b>{fmt(selectedSite.lat, 5)} · {fmt(selectedSite.lon, 5)}</b></div>
                    {sel && <div className="sd-site-detail-kv"><span>Bénéfice du plan</span><b>+{fmt(sel[cfg.reached])} {ppl} · +{fmt(sel[cfg.vulnerable])} ◆</b></div>}
                    <div className="sd-site-detail-flags">
                      <span>Contraintes</span>
                      {selectedConstraint ? <SiteFlags k={selectedConstraint} /> : <span className="sd-note">Fiche de contrainte indisponible.</span>}
                    </div>
                    {selectedConstraint ? (
                      <div className="sd-site-detail-raw">
                        <div><span>Aire protégée</span><b>{Number(selectedConstraint.in_protected_area_osm) === 1 ? String(selectedConstraint.protected_area_name_osm || "oui — exclu") : selectedConstraint.dist_protected_area_m != null ? `${fmt(selectedConstraint.dist_protected_area_m)} m` : "–"}</b></div>
                        <div><span>Forêt</span><b>{Number(selectedConstraint.in_forest_osm) === 1 ? String(selectedConstraint.forest_type_osm || "oui") : selectedConstraint.dist_forest_m != null ? `${fmt(selectedConstraint.dist_forest_m)} m` : "–"}</b></div>
                        <div><span>Rivière</span><b>{Number(selectedConstraint.near_river_100m) === 1 ? `à ${fmt(selectedConstraint.dist_river_m)} m — à vérifier` : selectedConstraint.dist_river_m != null ? `${fmt(selectedConstraint.dist_river_m)} m` : "–"}</b></div>
                        <div><span>Crue 100 ans</span><b className={Number(selectedConstraint.flood_zone_100yr_jrc) === 1 ? "ko" : "ok"}>{Number(selectedConstraint.flood_zone_100yr_jrc) === 1 ? "oui — exclu" : "non"}</b></div>
                        <div><span>Crue 500 ans</span><b>{Number(selectedConstraint.flood_zone_500yr_jrc) === 1 ? "signal à vérifier" : "non"}</b></div>
                      </div>
                    ) : <p className="sd-note">Aucune donnée de contrainte pour ce site.</p>}
                    <p className="sd-note">Sélection sur données (pente, route, population, OSM/JRC) : à confirmer sur le terrain.</p>
                    <button type="button" className="sd-linkbtn" onClick={() => flyTo([selectedSite.lon, selectedSite.lat])}>Centrer sur la carte →</button>
                  </section>
                )}
                {provinceCandidates.length > 0 && (
                  <>
                    <div className="sd-cand-head">
                      <div>
                        <b>Sites candidats · {scen.province}</b>
                        <span>{fmt(provinceCandidates.length)} endroits possibles · pente ≤ 15 %, route à moins de 2 km, 1 000 hab. à 5 km</span>
                      </div>
                      <button type="button" role="switch" aria-checked={scen.showCandidates} className={`sw${scen.showCandidates ? "" : " off"}`}
                        aria-label="Afficher les sites candidats" onClick={() => setScen({ showCandidates: !scen.showCandidates })} />
                    </div>
                    {scen.showCandidates && (
                      <div className="sd-cand-legend">
                        <div><i style={{ background: SITE_COLORS.g }} />Aucune contrainte repérée</div>
                        <div><i style={{ background: SITE_COLORS.o }} />À vérifier : forêt, rivière à moins de 100 m ou crue de 500 ans</div>
                        <div><i style={{ background: SITE_COLORS.r }} />Exclu : aire protégée ou crue de 100 ans</div>
                        <div className="muted">★ = sites choisis par le plan affiché · survol d&apos;un point = détail</div>
                      </div>
                    )}
                  </>
                )}
                <h3 className="sd-sec-title">Sites du plan {sel ? CONFIG.objectives[sel.objective].label.toLowerCase() : "sélectionné"}</h3>
                <p className="sd-note">Cliquez sur une étoile sur la carte ou sur un site ci-dessous pour afficher sa fiche.</p>
                {sel && sites.length ? sites.map((st) => (
                  <button type="button" key={st.site_id} className={`sd-site${scen.selectedSite === st.site_id ? " on" : ""}`}
                    onClick={() => { setScen({ selectedSite: st.site_id }); setDockTab("sites"); setDockOpen(true); flyTo([st.lon, st.lat]); }}>
                    <span className="sd-star">★</span>
                    <span className="sd-site-main">
                      {st.commune_name_fr}
                      <small>site {st.site_id} · {fmtMAD(st.cost_mad)}</small>
                      <SiteFlags k={data.siteConstraints.get(`${st.province}:${st.site_id}`) ?? data.siteConstraints.get(String(st.site_id)) ?? st} />
                    </span>
                  </button>
                )) : <p className="sd-empty">Aucun site pour ce plan.</p>}
              </div>
            )}

            {dockTab === "map" && <MapTools />}
            {dockTab === "assistant" && (
              <DockAssistant onOpen={(prompt) => {
                setDockOpen(false);
                setState({ copilotOpen: true, copilotPrompt: prompt ?? null });
              }} />
            )}

            {dockTab === "hypotheses" && (
              <div className="sd-hypotheses">
                <h3 className="sd-sec-title">Hypothèses et limites</h3>
                <p>{warn}</p>
                <div className="sd-kv"><span>Coût par site</span><b>{cfg.costPerSite}</b></div>
                <div className="sd-kv"><span>Non pris en compte</span><b>Personnel, foncier</b></div>
                <div className="sd-kv"><span>Source</span><b>{data.source === "api" ? "API PostGIS" : "Fichiers handoff"}</b></div>
                <p className="sd-note">Trois options = trois compromis, jamais un classement. Les sites sont des propositions à vérifier sur le terrain.</p>
                <Link href="/method" className="sd-linkbtn">Méthode &amp; limites →</Link>
              </div>
            )}
          </div>
        </section>
      )}
    </aside>
  );
}
