"use client";
// Scénarios d'investissement (R2): three plans = three trade-offs, never a ranking.
import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { CONFIG, type Objective, type ScenType } from "@/lib/config";
import { HttpError, loadScenarios, solveLive } from "@/lib/data";
import { fmt, fmtMAD } from "@/lib/format";
import { flyTo, flyToSites, setState, useUI, type UIState } from "@/lib/store";
import type { Plan, ScenData } from "@/lib/types";

const cap = (s: string) => s[0].toUpperCase() + s.slice(1);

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
      const res = await solveLive(b, t, hc);
      setScen({ live: { ...res, budget: b, threshold: t, hc }, mode: "live", loading: false,
        liveMsg: `✓ Calculé en direct : ${fmtMAD(b)}, seuil ${t} min${hc ? ", douars haute confiance" : ""}.` });
    } catch (err) {
      const status = err instanceof HttpError ? err.status : 0;
      setScen({ mode: "pre", loading: false, liveMsg: status === 503
        ? "⚠ Le serveur ne peut pas calculer en direct : il lui manque la matrice des temps site → douar (data/interim/chefchaouen_site_douar_times.parquet). Les plans précalculés restent affichés."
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

export default function ScenariosView() {
  const data = useUI((s) => s.data)!;
  const scen = useUI((s) => s.scen);
  const [error, setError] = useState<string | null>(null);
  const cfg = CONFIG.scenarios[scen.type];
  const setScen = (p: Partial<UIState["scen"]>) => setState((s) => ({ scen: { ...s.scen, ...p } }));
  const canLive = data.source === "api" && scen.type === "health";

  // Load the plans of the selected equipment type.
  useEffect(() => {
    if (scen.data[scen.type]) return;
    let alive = true;
    loadScenarios(scen.type, data.source)
      .then((d) => { if (alive) setState((s) => ({ scen: { ...s.scen, data: { ...s.scen.data, [scen.type]: d } } })); })
      .catch((err: Error) => alive && setError(`Scénarios introuvables : ${err.message}`));
    return () => { alive = false; };
  }, [scen.type, data.source]); // eslint-disable-line react-hooks/exhaustive-deps

  const live = scen.mode === "live" && scen.live && scen.type === "health" ? scen.live : null;
  const plans = live ? live.plans : plansFor(scen.data[scen.type], scen.budget, scen.threshold);
  const sel = plans.find((p) => p.objective === scen.objective) || plans[1] || plans[0];
  const siteList = live ? live.sites : scen.data[scen.type]?.sites ?? [];
  const sites = sel ? siteList.filter((s) => s.plan_id === sel.plan_id) : [];
  const siteKey = sites.map((s) => s.site_id).join("|") + (sel?.plan_id ?? "");

  // Draw the selected plan's sites on the map and frame them.
  useEffect(() => {
    setState({ sites });
    flyToSites(sites);
  }, [siteKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setState({ sites: [] }), []);

  const setType = (type: ScenType) => {
    if (type === scen.type) return;
    setScen({ type, ...CONFIG.scenarios[type].defaults, mode: "pre" });
  };

  const top = (
    <header className="top scen-only" id="scen-top">
      <div className="pill seg" role="group" aria-label="Équipement"><span className="lbl">Équipement</span>
        <button className={scen.type === "health" ? "on" : ""} onClick={() => setType("health")}>🏥 Centre de santé</button>
        <button className={scen.type === "school" ? "on" : ""} onClick={() => setType("school")}>🏫 École</button>
      </div>
      <div className={`pill seg${live ? " dim" : ""}`} role="group" aria-label="Budget"><span className="lbl">Budget</span>
        {cfg.budgets.map((b) => <button key={b} className={b === scen.budget ? "on" : ""} onClick={() => setScen({ budget: b, mode: "pre" })}>{fmtMAD(b)}</button>)}
      </div>
      <div className={`pill seg${live ? " dim" : ""}`} role="group" aria-label="Seuil"><span className="lbl">Seuil</span>
        {cfg.thresholds.map((t) => <button key={t} className={t === scen.threshold ? "on" : ""} onClick={() => setScen({ threshold: t, mode: "pre" })}>{t} min</button>)}
      </div>
      <div className="pill hyp">⚠ Hypothèse : {cfg.costPerSite}</div>
      {canLive && <button className={`pill livebtn${live ? " on" : ""}`} onClick={() => setScen({ liveOpen: !scen.liveOpen })}>⚙ Calcul en direct</button>}
    </header>
  );

  if (error) return <>{top}<div className="error glass-strong">{error}</div></>;
  if (!sel) {
    return (
      <>
        {top}
        <section className="scen-plans scen-only">
          {scen.liveOpen && canLive && <div className="glass sp-live"><LiveForm scen={scen} /></div>}
          <div className="glass sp-empty">{scen.data[scen.type] ? "Aucun scénario pour ces réglages." : "Chargement des scénarios…"}</div>
        </section>
      </>
    );
  }

  const ppl = cfg.people.split(" (")[0];
  const twinOf = (p: Plan) => plans.find((q) => q !== p && q.selected_site_ids === p.selected_site_ids && plans.indexOf(q) < plans.indexOf(p));
  const thr = `${sel.threshold_min} min${scen.type === "health" ? " (hiver)" : ""}`;
  const warn = `Options sous ce scénario, pas une recommandation fixe. ${scen.type === "school" ? "Demande = enfants de moins de 15 ans (approximation de l'âge scolaire). " : ""}`
    + `Non pris en compte : personnel, foncier, zones inondables, aires protégées. Hypothèse de coût : ${cfg.costPerSite}.`;

  // Click a folded plan: open it (and fold the other one). Click the open plan's header: fold everything.
  const clickPlan = (p: Plan) => {
    if (p === sel && scen.planOpen) setScen({ planOpen: false });
    else setScen({ objective: p.objective, planOpen: true });
  };

  return (
    <>
      {top}
      <section className="scen-plans scen-only">
        {scen.liveOpen && canLive && <div className="glass sp-live"><LiveForm scen={scen} /></div>}
        <div className="sp-hint glass">3 plans, 3 compromis · {cfg.label} — pas un classement : le planificateur choisit</div>
        <div className="plans">
          {plans.map((p) => {
            const o = CONFIG.objectives[p.objective], on = p === sel, open = on && scen.planOpen, twin = twinOf(p);
            const vul = p[cfg.vulnerable] ? `+${fmt(p[cfg.vulnerable])}` : "0";
            return (
              <div key={p.plan_id} className={`plan glass${on ? " on" : ""}${open ? " open" : ""}`}>
                <button className="plan-head" aria-expanded={open} onClick={() => clickPlan(p)}>
                  <span className="pn">{o.label}{live && on && <span className="livebadge">direct</span>}</span>
                  <span className="pc">{on ? (open ? "● sur la carte ▾" : "● sur la carte ▴") : "▴"}</span>
                  <span className="pm"><span title={`${cap(ppl)} ${cfg.fem ? "atteintes" : "atteints"}`}>👥 <b>+{fmt(p[cfg.reached])}</b></span><span title="dont plus vulnérables">❤ <b>{vul}</b></span></span>
                </button>
                {open && (
                  <div className="plan-body">
                    <div className="sub">{o.hint} · {fmtMAD(p.budget_mad)} · seuil {thr} · {fmt(p.sites_selected)} {p.sites_selected > 1 ? cfg.label : cfg.one}
                      {p.status && p.status !== "OPTIMAL" ? ` · solveur : ${p.status}` : ""}</div>
                    <div className="ba">
                      <Row label={`${cap(ppl)} ${cfg.fem ? "couvertes" : "couverts"}`} b={p.coverage_before_pct} a={p.coverage_after_pct} unit=" %" d={1} />
                      <Row label={`Au-delà de ${p.threshold_min} min`} b={p[cfg.uncoveredBefore]} a={p[cfg.uncoveredAfter]} />
                      <Row label="Plus vulnérables couverts" b={p.most_vulnerable_before_pct} a={p.most_vulnerable_after_pct} unit=" %" d={1} />
                      <Row label="Temps moyen" b={p.mean_time_before_min} a={p.mean_time_after_min} unit=" min" d={1} />
                    </div>
                    <div className="kv1"><span>Coût par {cfg.people.split(" ")[0].replace(/s$/, "")}</span><b>{fmtMAD(p[cfg.costPer])}</b></div>
                    {twin && <div className="same">Mêmes sites que le plan {CONFIG.objectives[twin.objective].label.toLowerCase()}</div>}
                    <div className="sl">
                      {sites.map((st) => (
                        <button key={st.site_id} className="s" onClick={() => flyTo([st.lon, st.lat])}>⭐<div>{st.commune_name_fr}<small>site {st.site_id} · {fmtMAD(st.cost_mad)}</small></div></button>
                      ))}
                    </div>
                    <div className="plan-warn">Options, pas une recommandation fixe <span className="info" tabIndex={0} title={warn} aria-label={warn}>ⓘ</span></div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </>
  );
}
