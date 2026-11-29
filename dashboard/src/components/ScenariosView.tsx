"use client";
// Investment Lab (R2) — one panel on the right. The user sets the equipment, the budget and the access threshold
// (no preset value), the plan is computed on the team's site → douar matrix (Stage 05b, winter), and every figure on
// screen — panel and map — comes from one calculation (lib/reach.ts `evaluate`). « Avant / Après » switches the map
// between today and the plan: douars that gain access turn from red to green, linked to the site that serves them.
import type { FormEvent, ReactNode } from "react";
import { useEffect, useMemo, useState } from "react";
import { CONFIG, type Objective, type ScenType } from "@/lib/config";
import { fmt, fmtMAD } from "@/lib/format";
import { flyToSites, setState, setView, useUI, type UIState } from "@/lib/store";
import { siteFlags } from "@/lib/sites";
import { candidateSites, evaluate, type GainResult } from "@/lib/reach";
import { solveTeamRules } from "@/lib/plan";
import { loadScenarios } from "@/lib/data";
import type { Plan, Row, ScenData, Site } from "@/lib/types";

/**
 * The 3 team plans (one per objective) for a budget and a threshold — used by the « Fiche décideur ».
 * Every site has the same cost, so a budget only matters through the number of sites it pays for.
 */
export function plansFor(d: ScenData | undefined, budget: number, threshold: number): Plan[] {
  if (!d) return [];
  const ref = d.plans.find((p) => p.sites_selected > 0 && Number(p.cost_used_mad) > 0);
  const unit = ref ? Number(ref.cost_used_mad) / ref.sites_selected : 0;
  const k = unit ? Math.floor(budget / unit + 1e-9) : 0;
  const same = (p: Plan) => p.threshold_min === threshold && (p.budget_mad === budget || (k > 0 && unit > 0 && Math.floor(p.budget_mad / unit + 1e-9) === k));
  return (Object.keys(CONFIG.objectives) as Objective[])
    .map((o) => d.plans.find((p) => p.objective === o && p.threshold_min === threshold && p.budget_mad === budget) ?? d.plans.find((p) => p.objective === o && same(p)))
    .filter((p): p is Plan => !!p);
}

/** The scenario shown everywhere (panel and map). Kept exported for the site picker. */
export interface Active {
  kind: "plan" | "live" | "custom";
  type: ScenType; objective: Objective | null; label: string; origin: string;
  plan: Plan | null; ids: string[]; sites: Site[]; budget: number; threshold: number;
}

const setScen = (p: Partial<UIState["scen"]>) => setState((s) => ({ scen: { ...s.scen, ...p } }));
const MAX_THR = 120; // the site → douar matrix (Stage 05b) stops at 120 min
const plural = (n: number, one: string, many = one + "s") => (Math.round(n) <= 1 ? one : many);
const signed = (n: number) => (n > 0 ? `+${fmt(n)}` : n < 0 ? `−${fmt(-n)}` : "0");
const hm = (m: number) => { const r = Math.round(m); return r < 60 ? `${r} min` : `${Math.floor(r / 60)} h ${String(r % 60).padStart(2, "0")}`; };

/** Screening flags of a site (Stage 05c). */
export function SiteFlags({ k }: { k?: Row }) {
  if (!k) return null;
  const flags = siteFlags(k);
  if (!flags.length) return <span className="lab-flags"><span className="ok" title="Aucun signal repéré (parc, forêt, rivière, crue)">aucun signal</span></span>;
  return <span className="lab-flags">{flags.map((f) => <span key={f.text} className={f.level} title={f.hint}>{f.text}</span>)}</span>;
}

/** Sites a budget can pay for (the cost per site is the same for every site of a type). */
export function capacity(type: ScenType, budget: number): number {
  return Math.floor(budget / CONFIG.scenarios[type].costMad + 1e-9);
}

function Switch({ on, label, sub, onClick, swatch }: { on: boolean; label: string; sub?: string; onClick: () => void; swatch?: ReactNode }) {
  return (
    <button type="button" role="switch" aria-checked={on} className="sx-sw" onClick={onClick}>
      {swatch && <span className="sx-sw-sym" aria-hidden="true">{swatch}</span>}
      <span className="sx-sw-t">{label}{sub && <small>{sub}</small>}</span>
      <i className={`sw${on ? "" : " off"}`} aria-hidden="true" />
    </button>
  );
}
const Star = ({ c = "#059669", s = 14 }: { c?: string; s?: number }) => (
  <svg width={s} height={s} viewBox="-28 -28 56 56" aria-hidden="true"><path d="M0,-26 L7,-8 L26,-8 L11,4 L17,23 L0,12 L-17,23 L-11,4 L-26,-8 L-7,-8Z" fill={c} stroke="#fff" strokeWidth="5" /></svg>
);

export default function ScenariosView() {
  const data = useUI((s) => s.data)!;
  const scen = useUI((s) => s.scen);
  const type = scen.type;
  const cfg = CONFIG.scenarios[type];
  const unit = type === "health" ? "habitants" : "enfants (7-12 ans)";
  const unitShort = type === "health" ? "hab." : "enfants";
  const one = type === "health" ? "centre" : "école";

  // Inputs start empty: the user decides the budget and the threshold (no suggested value).
  // Coming back from the « Fiche décideur » (« Modifier ce scénario »): the inputs show the current scenario.
  const prev = scen.mode === "custom" && scen.custom && scen.custom.type === type ? scen.custom : null;
  const [budgetIn, setBudgetIn] = useState(prev ? String(prev.budget / 1e6) : "");
  const [thrIn, setThrIn] = useState(prev ? String(prev.threshold) : "");
  const [msg, setMsg] = useState("");
  const [team, setTeam] = useState<Plan[]>([]);
  useEffect(() => { let on = true; setTeam([]); loadScenarios(type, data.source).then((d) => { if (on) setTeam(d.plans); }).catch(() => {}); return () => { on = false; }; }, [type, data.source]);
  const budget = Math.round(Number(budgetIn.replace(",", ".")) * 1e6);
  const thr = Math.round(Number(thrIn.replace(",", ".")));
  const k = budget > 0 ? capacity(type, budget) : 0;
  const nCand = useMemo(() => data.candidates.filter((c) => c[cfg.candidateKey] === 1).length, [data, cfg.candidateKey]);
  const valid = budget > 0 && k >= 1 && thr >= 5 && thr <= MAX_THR;

  const plan = scen.mode === "custom" && scen.custom && scen.custom.type === type ? scen.custom : null;
  const sites = useMemo(() => (plan ? candidateSites(data, plan.ids, type) : []), [plan, data, type]);
  const ev: GainResult | null = useMemo(() => (plan && plan.ids.length ? evaluate(data, plan.ids, plan.threshold, type) : null), [plan, data, type]);
  const after = scen.compare === "after";
  // Douars each retained site brings under the threshold (a douar reached by two sites counts for both): the same rule
  // as the links on the map, so every site shows what it serves.
  const served = useMemo(() => {
    const out = new Map<string, { people: number; rows: Array<{ lon: number; lat: number }> }>();
    if (!ev || !plan) return out;
    const gained = new Map(ev.gainRows.map((r) => [r.code, r]));
    for (const id of plan.ids) {
      const o = { people: 0, rows: [] as Array<{ lon: number; lat: number }> };
      for (const [code, t] of data.reach?.get(id) || []) {
        const r = gained.get(code);
        if (r && t <= plan.threshold) { o.people += r.people; o.rows.push({ lon: r.lon, lat: r.lat }); }
      }
      out.set(id, o);
    }
    return out;
  }, [ev, plan, data]);
  const focus = scen.focus;
  // Click on a retained site: the map flies to it and frames the douars it serves; its links stand out. Again: all sites.
  const goToSite = (s: Site) => {
    const id = String(s.site_id);
    if (focus === id) { setScen({ focus: "" }); flyToSites(sites, ev?.gainRows ?? [], { top: 70, bottom: 70, left: 60, right: 460 }); return; }
    setScen({ focus: id, compare: "after", showLinks: true });
    flyToSites([s], served.get(id)?.rows ?? [], { top: 90, bottom: 90, left: 90, right: 480 });
  };

  // Map: selected sites, their effect (before / after), candidate sites; cleared when leaving the view.
  useEffect(() => {
    setScen({ focus: "" });
    setState({ sites, gain: ev });
    if (sites.length) flyToSites(sites, ev?.gainRows ?? [], { top: 70, bottom: 70, left: 60, right: 460 });
  }, [sites, ev]);
  useEffect(() => () => setState({ sites: [], gain: null }), []);
  useEffect(() => { setScen({ showCandidates: true, showLinks: true, showAll: true, compare: "after" }); }, []);

  const setType = (t: ScenType) => { if (t !== type) { setScen({ type: t, mode: "pre", custom: null }); setMsg(""); } };
  const run = (e?: FormEvent) => {
    e?.preventDefault();
    if (!(budget > 0)) { setMsg("Indique un budget en millions de MAD."); return; }
    if (k < 1) { setMsg(`Budget insuffisant : un ${cfg.one} coûte ${fmtMAD(cfg.costMad)}.`); return; }
    if (!(thr >= 5 && thr <= MAX_THR)) { setMsg(`Indique un seuil d'accès entre 5 et ${MAX_THR} minutes (la matrice site → douar de l'équipe s'arrête à ${MAX_THR} min).`); return; }
    apply(k, budget, thr, scen.objective);
  };
  // The plan: the team's own CP-SAT plan when the settings are on its grid, else the same rules solved here.
  const apply = (kk: number, b: number, t: number, o: Objective) => {
    const tp = team.find((p) => p.objective === o && Number(p.threshold_min) === t && capacity(type, Number(p.budget_mad)) === kk);
    const sol = solveTeamRules(data, type, kk, t, o);
    const ids = tp ? String(tp.selected_site_ids || "").split(/[;|,]/).map((x) => x.trim()).filter(Boolean) : sol.ids;
    const origin = tp ? { team: true, id: tp.plan_id, status: String(tp.status || "") } : { team: false, id: "", status: "" };
    setMsg(ids.length === 0 ? (sol.info.nNeed === 0 ? `Aucun douar localisé n'est au-delà de ${t} min aujourd'hui : rien à gagner à ce seuil.` : `Aucun site candidat n'amène de douar sous ${t} min.`) :
      ids.length < kk ? `${ids.length} ${plural(ids.length, one)} suffisent : un ${one} de plus n'amènerait aucun douar de plus sous ${t} min (avec un seul site par commune).` : "");
    setScen({ mode: "custom", custom: { type, ids, budget: b, threshold: t, objective: o, origin, info: sol.info }, compare: "after" });
  };
  // Changing the objective recomputes the current plan with the same budget and threshold.
  const setObjective = (o: Objective) => {
    setScen({ objective: o });
    if (plan) apply(capacity(type, plan.budget), plan.budget, plan.threshold, o);
  };

  const origin = plan?.origin ?? { team: false, id: "", status: "" };
  const prob = plan?.info ?? null;
  const allocated = sites.length * cfg.costMad;
  const pctB = ev ? ev.covBefore : 0, pctA = ev ? ev.covAfter : 0;

  return (
    <aside className="sx scen-only" id="scen" aria-label="Scénario d'investissement">
      <header className="sx-head">
        <div className="sx-kicker">Laboratoire d&apos;investissement</div>
        <h2>Scénario d&apos;investissement</h2>
        <p>Choisis l&apos;équipement, ton budget et ton seuil d&apos;accès : le plan est calculé sur la matrice site → douar de l&apos;équipe (hiver).</p>
      </header>

      <form className="sx-card" onSubmit={run}>
        <div className="sx-field">
          <span className="sx-label">Équipement</span>
          <div className="sx-seg" role="group">
            {(["health", "school"] as ScenType[]).map((t) => (
              <button key={t} type="button" className={type === t ? "on" : ""} aria-pressed={type === t} onClick={() => setType(t)}>
                {t === "health" ? "Centre de santé" : "École primaire"}
              </button>
            ))}
          </div>
          <small className="sx-hint">{cfg.costPerSite} · {fmt(nCand)} sites candidats</small>
        </div>
        <div className="sx-row">
          <label className="sx-field">
            <span className="sx-label">Budget</span>
            <span className="sx-input"><input inputMode="decimal" type="number" min={0} step="any" placeholder="Montant" value={budgetIn} onChange={(e) => setBudgetIn(e.target.value)} /><em>M MAD</em></span>
            <small className="sx-hint">{budget > 0 ? (k >= 1 ? `= ${fmt(k)} ${plural(k, one)} au plus` : `moins d'un ${one}`) : " "}</small>
          </label>
          <label className="sx-field">
            <span className="sx-label">Seuil d&apos;accès (hiver)</span>
            <span className="sx-input"><input inputMode="numeric" type="number" min={5} max={120} step={1} placeholder="Durée" value={thrIn} onChange={(e) => setThrIn(e.target.value)} /><em>min</em></span>
            <small className="sx-hint">jusqu&apos;{type === "health" ? "au centre de santé" : "à l'école"}</small>
          </label>
        </div>
        <div className="sx-field">
          <span className="sx-label">Objectif</span>
          <div className="sx-seg three" role="group">
            {(Object.keys(CONFIG.objectives) as Objective[]).map((o) => (
              <button key={o} type="button" className={scen.objective === o ? "on" : ""} aria-pressed={scen.objective === o} onClick={() => setObjective(o)} title={CONFIG.objectives[o].rule}>
                {CONFIG.objectives[o].label}
              </button>
            ))}
          </div>
          <small className="sx-hint">{CONFIG.objectives[scen.objective].hint}</small>
        </div>
        <button className="sx-run" type="submit" disabled={!valid}>Calculer le plan</button>
        {msg && <p className="sx-msg" role="status">{msg}</p>}
      </form>

      {ev && plan && (
        <>
          <div className="sx-ba" role="group" aria-label="Avant ou après le plan">
            <button className={!after ? "on" : ""} aria-pressed={!after} onClick={() => setScen({ compare: "before" })}>Avant<small>aujourd&apos;hui</small></button>
            <button className={after ? "on" : ""} aria-pressed={after} onClick={() => setScen({ compare: "after" })}>Après<small>avec le plan</small></button>
          </div>

          <div className={`sx-origin${origin.team ? " team" : ""}`}>
            {origin.team
              ? <><b>Plan de l&apos;équipe</b> · solveur CP-SAT ({origin.status || "OPTIMAL"}) · <code>{origin.id}</code></>
              : origin.id.startsWith("fiche:")
                ? <><b>Site choisi depuis la fiche décideur</b> · meilleur site pour {origin.id.slice(6)}</>
                : <><b>Calculé avec les règles du solveur de l&apos;équipe</b> · même résultat que le CP-SAT sur ses 54 plans</>}
            {prob && <small>Aujourd&apos;hui {fmt(prob.nNeed)} {plural(prob.nNeed, "douar localisé", "douars localisés")} ({fmt(prob.needPeople)} {unitShort}) {prob.nNeed > 1 ? "sont" : "est"} au-delà de {plan.threshold} min ; {fmt(prob.nSites)} sites candidats peuvent en rapprocher au moins un. Un seul site par commune. Les {fmt(data.villages.filter((v) => v.geolocation_confidence === "unlocated").length)} douars sans coordonnées ne sont pas comptés.</small>}
          </div>

          <div className={`sx-card sx-hero${after ? " after" : ""}`}>
            {after ? (
              <>
                <b className="sx-big ok">{signed(ev.gainPeople)}</b>
                <span>{unit} passent sous {plan.threshold} min, dans {fmt(ev.gainRows.length)} {plural(ev.gainRows.length, "douar")}</span>
              </>
            ) : (
              <>
                <b className="sx-big bad">{fmt(ev.uncBefore)}</b>
                <span>{unit} sont aujourd&apos;hui au-delà de {plan.threshold} min</span>
              </>
            )}
            <div className="sx-cov">
              <div className="sx-cov-bar"><i className="b" style={{ width: `${pctB}%` }} />{after && <i className="a" style={{ left: `${pctB}%`, width: `${Math.max(0, pctA - pctB)}%` }} />}</div>
              <small>{fmt(after ? pctA : pctB, 1)} % sous {plan.threshold} min{after ? ` (avant ${fmt(pctB, 1)} %)` : ""}</small>
            </div>
          </div>

          <div className="sx-card">
            <table className="sx-cmp">
              <thead><tr><th /><th className={!after ? "on" : ""}>Avant</th><th className={after ? "on" : ""}>Après</th></tr></thead>
              <tbody>
                <tr><td>Sous {plan.threshold} min</td><td className={!after ? "on" : ""}>{fmt(pctB, 1)} %</td><td className={after ? "on" : ""}>{fmt(pctA, 1)} %</td></tr>
                <tr><td>Au-delà de {plan.threshold} min</td><td className={!after ? "on" : ""}>{fmt(ev.uncBefore)}</td><td className={after ? "on" : ""}>{fmt(ev.uncAfter)}</td></tr>
                <tr><td>Temps moyen</td><td className={!after ? "on" : ""}>{hm(ev.meanBefore)}</td><td className={after ? "on" : ""}>{hm(ev.meanAfter)}</td></tr>
                <tr><td title="Groupe d'équité de l'équipe">Double désavantage couvert</td><td className={!after ? "on" : ""}>{fmt(ev.vulBefore, 1)} %</td><td className={after ? "on" : ""}>{fmt(ev.vulAfter, 1)} %</td></tr>
              </tbody>
            </table>
            <div className="sx-budget">
              <div><span>Budget</span><b>{fmtMAD(plan.budget)}</b></div>
              <div className="sx-budget-bar"><i style={{ width: `${Math.min(100, (100 * allocated) / plan.budget)}%` }} /></div>
              <div className="sx-budget-row"><span>Alloué {fmtMAD(allocated)} · {fmt(sites.length)} {plural(sites.length, one)}</span><span>Restant {fmtMAD(Math.max(0, plan.budget - allocated))}</span></div>
            </div>
          </div>

          <div className="sx-card">
            <div className="sx-sec">Sites retenus <span className="sx-sec-hint">cliquer pour y aller sur la carte</span></div>
            <ol className="sx-sites">
              {sites.map((s, i) => {
                const sh = served.get(String(s.site_id));
                const on = focus === String(s.site_id);
                return (
                  <li key={s.site_id}>
                    <button className={on ? "on" : ""} aria-pressed={on} onClick={() => goToSite(s)}
                      title={on ? "Revenir à tous les sites" : "Aller à ce site sur la carte et voir les douars qu'il dessert"}>
                      <span className="sx-n"><Star s={18} /><i>{i + 1}</i></span>
                      <span className="sx-site-t"><b>{s.commune_name_fr || s.site_id}</b><small>{s.site_id}</small></span>
                      <span className="sx-site-g"><b>{signed(sh?.people ?? 0)}</b><small>{fmt(sh?.rows.length ?? 0)} {plural(sh?.rows.length ?? 0, "douar")} desservi{(sh?.rows.length ?? 0) > 1 ? "s" : ""}</small></span>
                    </button>
                  </li>
                );
              })}
            </ol>
            {sites.length > 1 && <small className="sx-hint">Un douar à portée de deux sites compte pour les deux : la somme peut dépasser le gain total.</small>}
          </div>

          <button type="button" className="sx-brief" onClick={() => { setState({ brief: { commune: "" } }); setView("brief"); }}>
            <span>Générer la fiche décideur</span><small>une page à imprimer, avec ce scénario</small>
          </button>
        </>
      )}

      <div className="sx-card">
        <div className="sx-sec">Sur la carte</div>
        <Switch on={scen.showCandidates} label="Sites candidats" sub={`${fmt(nCand)} sites valides, en bleu`} onClick={() => setScen({ showCandidates: !scen.showCandidates })}
          swatch={<i className="sx-dot" style={{ background: "#2563eb" }} />} />
        <Switch on={scen.showLinks} label="Liaisons site → douar" sub="douars servis par chaque site (vue Après)" onClick={() => setScen({ showLinks: !scen.showLinks })}
          swatch={<i className="sx-line" />} />
        <Switch on={scen.showAll} label="Tous les douars" sub="sinon : seulement ceux que le plan change" onClick={() => setScen({ showAll: !scen.showAll })}
          swatch={<i className="sx-dot" style={{ background: "#1e1b4b" }} />} />
        {ev && (
          <div className="sx-legend">
            {after
              ? <span><i style={{ background: "#16a34a" }} />gagne l&apos;accès grâce au plan</span>
              : <span><i style={{ background: "#c0262d" }} />gagnera l&apos;accès avec le plan</span>}
            <span><i style={{ background: "#1e1b4b" }} />reste au-delà du seuil</span>
            <span><i style={{ background: "#ffffff", boxShadow: "inset 0 0 0 1px #cbd5e1" }} />déjà sous le seuil</span>
            <span><Star s={13} />site retenu</span>
          </div>
        )}
      </div>

      <p className="sx-note">
        Calcul sur la matrice site → douar de l&apos;équipe (étape 05b, hiver) et les sites candidats de l&apos;étape 05c.
        Sur la grille de l&apos;équipe (santé 4/8/12 M MAD × 60/90/120 min, écoles 2/4/6 M MAD × 15/30/45 min), le plan affiché
        est celui du solveur CP-SAT (output/tables). Ailleurs, mêmes règles : douars localisés au-delà du seuil, poids
        population × (1 + 0,5 × vulnérabilité), un site par commune. Seuil maximal {MAX_THR} min (limite de la matrice).
        Liaisons en ligne droite (le temps, lui, suit les routes). Coût : capital seul.
      </p>
    </aside>
  );
}
