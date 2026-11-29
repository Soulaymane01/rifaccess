"use client";
// Investment Lab — site selection. Lists every real candidate site of the team's data (Stage 09 + 05c), lets the
// user tick sites within the budget, calculates their effect with the same function as the plans (lib/reach.ts),
// compares it with the optimized plans and applies it as « Ma sélection ».
import { useEffect, useMemo, useRef, useState } from "react";
import { CONFIG, type Objective } from "@/lib/config";
import { fmt, fmtMAD } from "@/lib/format";
import { flyTo, setState, useUI, type UIState } from "@/lib/store";
import { siteFlags } from "@/lib/sites";
import { candidateSites, evaluate, soloDouars, soloImpacts, type GainResult } from "@/lib/reach";
import type { Candidate } from "@/lib/types";
import { SiteFlags, type Active } from "./ScenariosView";

const PAGE = 40;
const setScen = (p: Partial<UIState["scen"]>) => setState((s) => ({ scen: { ...s.scen, ...p } }));

type Tab = "ok" | "other";
type Sort = "solo" | "commune" | "id";

/** Why a site is not given to the solver (same rules as pipelines 11 / 14). */
function reason(c: Candidate, near: "near_existing_health" | "near_existing_school", nearText: string): string {
  if (c.in_protected_area_osm === 1) return "Exclu : aire protégée (parc national de Talassemtane, OSM)";
  if (c.flood_zone_100yr_jrc === 1) return "Exclu : zone inondable de 100 ans (JRC)";
  if (c[near] === 1) return `Écarté : ${nearText}`;
  return "";
}

export default function SitePicker({ active, evals }: { active: Active; evals: Map<Objective, GainResult> }) {
  const data = useUI((s) => s.data)!;
  const scen = useUI((s) => s.scen);
  const cfg = CONFIG.scenarios[active.type];
  const unit = active.type === "health" ? "hab." : "enfants";
  const thr = active.threshold, budget = active.budget;

  const [q, setQ] = useState("");
  const [commune, setCommune] = useState("");
  const [flag, setFlag] = useState<"" | "clean" | "flag">("");
  const [tab, setTab] = useState<Tab>("ok");
  const [sort, setSort] = useState<Sort>("solo");
  const [minImpact, setMinImpact] = useState(0);
  const [limit, setLimit] = useState(PAGE);
  const [result, setResult] = useState<{ key: string; ev: GainResult } | null>(null);
  const listRef = useRef<HTMLOListElement>(null);

  const solo = useMemo(() => soloImpacts(data, thr, active.type), [data, thr, active.type]);
  const all = data.candidates;
  const ok = useMemo(() => all.filter((c) => c[cfg.candidateKey] === 1), [all, cfg.candidateKey]);
  const other = useMemo(() => all.filter((c) => c[cfg.candidateKey] !== 1), [all, cfg.candidateKey]);
  const communes = useMemo(() => [...new Map(all.map((c) => [c.commune_code, c.commune_name_fr])).entries()].sort((a, b) => a[1].localeCompare(b[1], "fr")), [all]);

  const draft = scen.draft;
  const draftKey = draft.join(",");
  const focus = scen.focus;
  const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

  const rows = useMemo(() => {
    const nq = norm(q.trim());
    const list = (tab === "ok" ? ok : other).filter((c) =>
      (!nq || norm(c.commune_name_fr).includes(nq) || c.site_id.toLowerCase().includes(nq))
      && (!commune || c.commune_code === commune)
      && (!flag || (flag === "clean" ? siteFlags(c).length === 0 : siteFlags(c).length > 0))
      && (tab !== "ok" || !minImpact || (solo.get(c.site_id)?.people ?? 0) >= minImpact));
    const by = sort === "solo" ? (a: Candidate, b: Candidate) => (solo.get(b.site_id)?.people ?? 0) - (solo.get(a.site_id)?.people ?? 0) || a.site_id.localeCompare(b.site_id)
      : sort === "commune" ? (a: Candidate, b: Candidate) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr") || a.site_id.localeCompare(b.site_id)
      : (a: Candidate, b: Candidate) => a.site_id.localeCompare(b.site_id);
    return list.sort(by);
  }, [tab, ok, other, q, commune, flag, sort, solo, minImpact]);

  // Map: the draft is drawn as proposed sites; its effect only once calculated (and still up to date).
  const fresh = result && result.key === `${draftKey}|${thr}|${active.type}` ? result.ev : null;
  useEffect(() => {
    setState({ sites: candidateSites(data, draft, active.type), gain: fresh });
  }, [draftKey, fresh]); // eslint-disable-line react-hooks/exhaustive-deps

  // A candidate focused from the map: make sure it is in the visible list and scroll to it.
  useEffect(() => {
    if (!focus) return;
    const c = data.candById.get(focus); if (!c) return;
    const isOk = c[cfg.candidateKey] === 1;
    if ((isOk ? "ok" : "other") !== tab) setTab(isOk ? "ok" : "other");
    const i = rows.findIndex((r) => r.site_id === focus);
    if (i < 0 && (q || commune || flag || minImpact)) { setQ(""); setCommune(""); setFlag(""); setMinImpact(0); return; }
    if (i >= limit) setLimit(i + 10);
    window.requestAnimationFrame(() => listRef.current?.querySelector(`[data-site="${focus}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }, [focus, rows]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setLimit(PAGE); }, [q, commune, flag, tab, sort, minImpact]);

  const used = draft.length * cfg.costMad;
  const left = budget - used;
  const over = left < 0;
  const draftC = draft.map((id) => data.candById.get(id)).filter((c): c is Candidate => !!c);
  const dupCommunes = [...new Set(draftC.map((c) => c.commune_code).filter((code, i, a) => a.indexOf(code) !== i))]
    .map((code) => draftC.find((c) => c.commune_code === code)!.commune_name_fr);

  // Add / remove a site; in « replace » mode the ticked site takes the place of the one being replaced.
  const replacing = scen.replacing && draft.includes(scen.replacing) ? scen.replacing : "";
  const toggle = (id: string) => {
    if (replacing && !draft.includes(id)) { setScen({ draft: draft.map((x) => (x === replacing ? id : x)), replacing: "", focus: id }); return; }
    setScen({ draft: draft.includes(id) ? draft.filter((x) => x !== id) : [...draft, id], replacing: replacing === id ? "" : replacing });
  };
  const focusOn = (c: Candidate) => { setScen({ focus: focus === c.site_id ? "" : c.site_id }); if (focus !== c.site_id) flyTo([c.lon, c.lat], 12.2, 45); };
  const calc = () => { if (!draft.length || over) return; setResult({ key: `${draftKey}|${thr}|${active.type}`, ev: evaluate(data, draft, thr, active.type) }); };
  const apply = () => {
    if (!fresh) return;
    setScen({ custom: { type: active.type, ids: [...draft], budget, threshold: thr }, mode: "custom", picker: false, focus: "", replacing: "", compare: "after", gainList: false });
  };
  const close = () => setScen({ picker: false, focus: "", replacing: "" });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !(e.target as HTMLElement)?.closest?.(".lab-pop")) close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Best optimized plan at the same settings, to compare with (same calculation).
  const refs = [...evals.entries()].filter(([, e]) => e.complete);
  const bestRef = refs.sort((a, b) => b[1].gainPeople - a[1].gainPeople)[0];
  const step = fresh ? 3 : draft.length ? 2 : 1;

  return (
    <aside className="lab-picker scen-only" aria-label="Choisir les sites d'investissement">
      <header className="lp-head">
        <div>
          <h2>Choisir les sites</h2>
          <p>{fmt(ok.length)} sites candidats valides pour {cfg.label === "centres de santé" ? "un centre de santé" : "une école primaire"} · {fmt(other.length)} écartés par les règles</p>
        </div>
        <button className="lp-x" onClick={close} aria-label="Fermer le choix des sites">
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 3l8 8M11 3l-8 8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" /></svg>
        </button>
      </header>

      <ol className="lp-steps" aria-label="Étapes">
        <li className={step === 1 ? "now" : "done"}><i>1</i>Choisir</li>
        <li className={step === 2 ? "now" : step > 2 ? "done" : ""}><i>2</i>Calculer</li>
        <li className={step === 3 ? "now" : ""}><i>3</i>Appliquer</li>
      </ol>

      <div className="lp-cfg">
        <span>{cfg.label === "centres de santé" ? "Centre de santé" : "École primaire"}</span><span>{fmtMAD(cfg.costMad)} / site</span><span>seuil {thr} min · hiver</span><span>1 site par commune (règle du solveur)</span>
      </div>

      <div className="lp-filters">
        <div className="lab-seg sm" role="tablist" aria-label="Statut des sites">
          <button role="tab" aria-selected={tab === "ok"} className={tab === "ok" ? "on" : ""} onClick={() => setTab("ok")}>Valides · {fmt(ok.length)}</button>
          <button role="tab" aria-selected={tab === "other"} className={tab === "other" ? "on" : ""} onClick={() => setTab("other")} title="Exclus (parc, crue de 100 ans) ou déjà desservis par un équipement à moins d'1 km">Écartés · {fmt(other.length)}</button>
        </div>
        <label className="lp-search">
          <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="4.8" fill="none" stroke="currentColor" strokeWidth="1.6" /><path d="M10.6 10.6 14 14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Commune ou identifiant (M2-0389)" aria-label="Rechercher un site" />
        </label>
        <div className="lp-row">
          <select value={commune} onChange={(e) => setCommune(e.target.value)} aria-label="Filtrer par commune">
            <option value="">Toutes communes</option>
            {communes.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
          <select value={flag} onChange={(e) => setFlag(e.target.value as typeof flag)} aria-label="Filtrer par signal de terrain">
            <option value="">Tous signaux</option>
            <option value="clean">Sans signal</option>
            <option value="flag">Avec signal à vérifier</option>
          </select>
          <select value={minImpact} onChange={(e) => setMinImpact(Number(e.target.value))} aria-label="Filtrer par impact seul" disabled={tab !== "ok"}>
            <option value={0}>Tout impact</option>
            <option value={1}>Impact &gt; 0</option>
            <option value={500}>≥ 500 {unit}</option>
            <option value={1000}>≥ 1 000 {unit}</option>
          </select>
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Trier">
            <option value="solo">Tri : impact seul</option>
            <option value="commune">Tri : commune</option>
            <option value="id">Tri : identifiant</option>
          </select>
        </div>
        <p className="lp-cost">Même coût pour chaque site : {fmtMAD(cfg.costMad)} (capital seul, hypothèse de l&apos;équipe). Pas de filtre par coût : il ne varie pas selon le site.</p>
        <div className="lp-n" aria-live="polite" title={tab === "ok" ? `Impact seul : ${unit} qui passeraient sous ${thr} min avec ce site uniquement` : undefined}>{fmt(rows.length)} site{rows.length > 1 ? "s" : ""}{tab === "ok" ? ` · à droite : impact seul sous ${thr} min` : " · non proposés au solveur"}</div>
      </div>

      {replacing && (
        <div className="lp-replace" role="status">Choisissez le site qui remplace <b>{data.candById.get(replacing)?.commune_name_fr} ({replacing})</b>.
          <button className="lp-link" onClick={() => setScen({ replacing: "" })}>Annuler</button></div>
      )}
      <ol className="lp-list" ref={listRef}>
        {rows.slice(0, limit).map((c) => {
          const s = solo.get(c.site_id), picked = draft.includes(c.site_id), open = focus === c.site_id, why = reason(c, cfg.nearKey, cfg.nearText);
          const inPlans = c[active.type === "health" ? "health_plans" : "school_plans"] as number;
          return (
            <li key={c.site_id} data-site={c.site_id} className={`${picked ? "picked" : ""}${open ? " open" : ""}${why ? " off" : ""}`}>
              <div className="lp-item">
                {tab === "ok" ? (
                  <button className="lp-tick" role="checkbox" aria-checked={picked} aria-label={`${picked ? "Retirer" : "Ajouter"} le site ${c.site_id}, ${c.commune_name_fr}`} onClick={() => toggle(c.site_id)}>
                    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">{picked ? <path d="M2.5 6.2 5 8.6l4.5-5" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" /> : <path d="M6 2.5v7M2.5 6h7" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />}</svg>
                  </button>
                ) : <span className="lp-tick dis" aria-hidden="true">–</span>}
                <button className="lp-body" aria-expanded={open} onClick={() => focusOn(c)}>
                  <span className="lp-nm"><b>{c.commune_name_fr}</b><small>{c.site_id}{inPlans ? ` · dans ${inPlans} plan${inPlans > 1 ? "s" : ""} de l'équipe` : ""}</small></span>
                  {why ? <span className="lp-why">{why}</span>
                    : <span className="lp-solo"><b>{s && s.people ? `+${fmt(s.people)}` : "0"}</b><small>{s ? `${fmt(s.douars)} douar${s.douars > 1 ? "s" : ""}` : ""}</small></span>}
                </button>
              </div>
              {open && (
                <dl className="lp-detail">
                  <div><dt>Position</dt><dd>{c.lat.toFixed(4)}° N, {Math.abs(c.lon).toFixed(4)}° O · {fmt(c.elevation_m)} m, pente {fmt(c.slope_pct, 1)} %</dd></div>
                  <div><dt>Route</dt><dd>{fmt(c.dist_road_m)} m d&apos;une route · {fmt(c.dist_paved_road_m)} m d&apos;une route goudronnée</dd></div>
                  <div><dt>Population proche</dt><dd>{fmt(c.pop_5km)} hab. à 5 km · {fmt(c.pop_10km)} à 10 km</dd></div>
                  <div><dt>Équipement existant</dt><dd>centre de santé à {fmt(c.dist_nearest_health_km, 1)} km · école à {fmt(c.dist_nearest_primary_school_km, 1)} km</dd></div>
                  {!why && s && <div><dt>Impact seul</dt><dd>+{fmt(s.people)} {unit} dans {fmt(s.douars)} douar{s.douars > 1 ? "s" : ""} sous {thr} min{s.vul ? `, dont ${fmt(s.vul)} en double désavantage` : ""}</dd></div>}
                  <div><dt>Signaux (05c)</dt><dd><SiteFlags k={c} /></dd></div>
                  {why && <div><dt>Statut</dt><dd className="red">{why}</dd></div>}
                  <div><dt>Coût</dt><dd>{fmtMAD(cfg.costMad)} (capital, hypothèse)</dd></div>
                  {!why && (() => {
                    const ds = soloDouars(data, c.site_id, thr, active.type);
                    return ds.length ? (
                      <div><dt>Douars atteints</dt><dd><ul className="lp-dl">{ds.slice(0, 5).map((d) => (
                        <li key={d.code}><b dir="rtl" lang="ar">{data.byCode.get(d.code)?.douar_name_ar || d.code}</b> <span>{d.before == null ? "–" : fmt(d.before)} → {fmt(d.after)} min · {fmt(d.people)} {unit}</span></li>
                      ))}{ds.length > 5 && <li className="more">+ {ds.length - 5} autre{ds.length - 5 > 1 ? "s" : ""}</li>}</ul><small className="lp-est">Temps estimés en hiver, avec ce site seul.</small></dd></div>
                    ) : null;
                  })()}
                  {!why && (
                    <div className="lp-dact">
                      <button className={`lab-btn${picked ? "" : " primary"}`} onClick={() => toggle(c.site_id)}>
                        {picked ? "Retirer du scénario" : replacing ? `Remplacer ${replacing} par ce site` : "Ajouter au scénario"}
                      </button>
                      <span>{picked ? "Il sera retiré du calcul." : replacing ? `Même coût : le budget restant ne change pas (${fmtMAD(left)}).` : left - cfg.costMad < 0 ? `Dépasserait le budget de ${fmtMAD(cfg.costMad - left)}.` : `${fmtMAD(cfg.costMad)} · reste ${fmtMAD(left - cfg.costMad)} après ajout`}</span>
                    </div>
                  )}
                </dl>
              )}
            </li>
          );
        })}
        {rows.length > limit && <li className="lp-more"><button onClick={() => setLimit(limit + PAGE)}>Afficher {fmt(Math.min(PAGE, rows.length - limit))} sites de plus ({fmt(rows.length - limit)} restants)</button></li>}
        {!rows.length && <li className="lp-empty">Aucun site ne correspond à ces filtres.</li>}
      </ol>

      <footer className="lp-foot">
        <div className="lp-sel">
          <div className="lp-sel-h"><b>Ma sélection · {fmt(draft.length)} site{draft.length > 1 ? "s" : ""}</b>
            {draft.length > 0 && <button className="lp-link" onClick={() => setScen({ draft: [] })}>Tout retirer</button>}
            {active.ids.length > 0 && draftKey !== active.ids.join(",") && <button className="lp-link" onClick={() => setScen({ draft: active.ids.filter((id) => data.candById.get(id)?.[cfg.candidateKey] === 1) })}>Repartir du plan affiché</button>}
          </div>
          {draftC.length > 0 && (
            <ul className="lp-chips">
              {draftC.map((c) => <li key={c.site_id} className={replacing === c.site_id ? "rep" : ""}><button onClick={() => focusOn(c)}>{c.commune_name_fr} <small>{c.site_id}</small></button>
                <button className="r" aria-label={`Remplacer ${c.site_id}`} title="Remplacer ce site" onClick={() => setScen({ replacing: replacing === c.site_id ? "" : c.site_id })}>⇄</button>
                <button className="x" aria-label={`Retirer ${c.site_id}`} title="Retirer" onClick={() => toggle(c.site_id)}>×</button></li>)}
            </ul>
          )}
          <div className={`lp-budget${over ? " over" : ""}`} role="meter" aria-valuemin={0} aria-valuemax={budget} aria-valuenow={used} aria-label="Budget utilisé">
            <div className="bar"><i style={{ width: `${Math.min(100, (100 * used) / budget)}%` }} /></div>
            <span>{fmtMAD(used)} sur {fmtMAD(budget)}</span>
            <b>{over ? `dépasse de ${fmtMAD(-left)}` : `reste ${fmtMAD(left)}`}</b>
          </div>
          {dupCommunes.length > 0 && <p className="lp-alert">Deux sites dans la même commune ({dupCommunes.join(", ")}) : le solveur de l&apos;équipe l&apos;interdit. Le calcul reste possible.</p>}
        </div>

        {fresh ? (
          <div className="lp-res" role="status">
            <div className="lp-res-h">Impact du scénario <span>calculé · même méthode que les plans de l&apos;équipe · hiver, seuil {thr} min</span></div>
            <div className="lp-res-big"><b>+{fmt(fresh.gainPeople)}</b> {unit} passent sous {thr} min · {fmt(fresh.gainRows.length)} douar{fresh.gainRows.length > 1 ? "s" : ""}</div>
            <dl className="lp-res-grid">
              <div><dt>Double désavantage</dt><dd className="red">+{fmt(fresh.gainVul)}</dd></div>
              <div><dt>Restent au-delà</dt><dd>{fmt(fresh.uncAfter)}</dd></div>
              <div><dt>Couverture</dt><dd>{fmt(fresh.covBefore, 1)} → {fmt(fresh.covAfter, 1)} %</dd></div>
              <div><dt>Temps moyen</dt><dd>{fmt(fresh.meanBefore, 1)} → {fmt(fresh.meanAfter, 1)} min</dd></div>
              <div><dt>Équipements</dt><dd>{fmt(draft.length)} · {fmtMAD(used)}</dd></div>
              <div><dt>Coût / bénéficiaire</dt><dd>{fresh.gainPeople ? fmtMAD(used / fresh.gainPeople) : "–"}</dd></div>
            </dl>
            {bestRef && (
              <div className="lp-res-cmp">
                {fresh.gainPeople >= bestRef[1].gainPeople
                  ? <>Au moins autant que le meilleur plan optimisé à ce budget ({CONFIG.objectives[bestRef[0]].label.toLowerCase()}, +{fmt(bestRef[1].gainPeople)}).</>
                  : <>Le plan optimisé « {CONFIG.objectives[bestRef[0]].label} » atteint +{fmt(bestRef[1].gainPeople)} {unit} avec le même budget ({signed(fresh.gainPeople - bestRef[1].gainPeople)}).</>}
              </div>
            )}
            <div className="lp-act">
              <button className="lab-btn primary" onClick={apply}>Appliquer ce scénario</button>
              <span>Il devient « Ma sélection » : panneau d&apos;impact, carte et comparaison.</span>
            </div>
          </div>
        ) : (
          <div className="lp-act">
            <button className="lab-btn primary" onClick={calc} disabled={!draft.length || over}>{result ? "Recalculer l'impact" : "Calculer l'impact du scénario"}</button>
            <span>{!draft.length ? "Ajoutez au moins un site pour calculer." : over ? `Budget dépassé de ${fmtMAD(-left)} : retirez un site ou augmentez le budget.` : result ? "La sélection a changé : l'ancien résultat n'est plus valable." : "Calcul instantané sur la matrice des temps de trajet de l'équipe."}</span>
          </div>
        )}
      </footer>
    </aside>
  );
}

const signed = (n: number) => (n > 0 ? `+${fmt(n)}` : n < 0 ? `−${fmt(-n)}` : "0");
