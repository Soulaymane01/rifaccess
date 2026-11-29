"use client";
// Fiche décideur: pick a commune on the map (left), its one-page sheet updates (right). Prints as one page.
// Linked to « Scénarios »: when a scenario has been computed there, the sheet presents that scenario (province and
// commune), with a button back to the Scénarios tab to change it; without one, it shows the team's balanced plan.
import { useEffect, useMemo, useState } from "react";
import { CONFIG, type ScenType } from "@/lib/config";
import { bestSitesForCommune, communeScenario } from "@/lib/plan";
import { loadScenarios } from "@/lib/data";
import { fmt, fmtMAD, sum } from "@/lib/format";
import { candidateSites, evaluate, planGains } from "@/lib/reach";
import { selectDouar, setState, setView, useUI } from "@/lib/store";
import { siteFlags } from "@/lib/sites";
import type { Commune, DataBundle, Plan, ScenData, Village } from "@/lib/types";
import { plansFor } from "./ScenariosView";

const RAMP = ["#3d8bd9", "#f0be3c", "#e86e32", "#c81e32"];
const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
/** Colour on the green → red ramp for t in [0, 1]. */
function ramp(t: number): string {
  const c = RAMP.map(hex), x = Math.max(0, Math.min(1, t)) * 3, i = Math.min(2, Math.floor(x)), f = x - i;
  return `rgb(${c[i].map((v, j) => Math.round(v + (c[i + 1][j] - v) * f)).join(",")})`;
}

/** Minutes written as « 2 h 07 » or « 45 min ». */
function hm(m: unknown): string {
  const n = Number(m);
  if (m == null || Number.isNaN(n)) return "–";
  const r = Math.round(n);
  return r < 60 ? `${r} min` : `${Math.floor(r / 60)} h ${String(r % 60).padStart(2, "0")}`;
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

/** Commune map coloured by mean EARI; click a commune to open its sheet, click it again to go back to the province. */
function CommuneMap({ data, focus, onPick }: { data: DataBundle; focus: string; onPick: (code: string) => void }) {
  const [hover, setHover] = useState<{ code: string; x: number; y: number } | null>(null);
  const W = 380, H = 300, pad = 8;
  const feats = (data.communeGeo?.features ?? []).filter((f) => f.properties.in_pilot);
  const rings = (f: (typeof feats)[number]): number[][][][] => (f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates);
  const pts = feats.flatMap((f) => rings(f).flat(2) as unknown as number[][]);
  const lon0 = Math.min(...pts.map((p) => p[0])), lon1 = Math.max(...pts.map((p) => p[0]));
  const lat0 = Math.min(...pts.map((p) => p[1])), lat1 = Math.max(...pts.map((p) => p[1]));
  const kx = Math.cos((((lat0 + lat1) / 2) * Math.PI) / 180);
  const sc = Math.min((W - 2 * pad) / ((lon1 - lon0) * kx), (H - 2 * pad) / (lat1 - lat0));
  const ox = (W - (lon1 - lon0) * kx * sc) / 2, oy = (H - (lat1 - lat0) * sc) / 2;
  const px = (lon: number) => (ox + (lon - lon0) * kx * sc).toFixed(1);
  const py = (lat: number) => (H - oy - (lat - lat0) * sc).toFixed(1);
  const vals = data.communes.map((c) => Number(c.mean_eari)).filter((x) => !Number.isNaN(x));
  const m0 = Math.min(...vals), m1 = Math.max(...vals);
  const path = (f: (typeof feats)[number]) => rings(f).map((poly) => poly.map((ring) => "M" + ring.map(([x, y]) => `${px(x)},${py(y)}`).join("L") + "Z").join("")).join("");
  const sel = feats.find((f) => String(f.properties.commune_code) === focus);
  const hv = hover ? data.communeByCode.get(hover.code) : null;
  return (
    <div className="bf-map" onMouseLeave={() => setHover(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Communes colorées par indice moyen : cliquer sur une commune pour afficher sa fiche">
        {feats.map((f) => {
          const code = String(f.properties.commune_code);
          const c = data.communeByCode.get(code);
          const on = code === focus;
          return (
            <path key={code} d={path(f)} className="bf-c" tabIndex={0} role="button"
              aria-label={`${c?.commune_name_fr ?? code}${on ? " (sélectionnée)" : ""}`}
              fill={c ? ramp((Number(c.mean_eari) - m0) / (m1 - m0 || 1)) : "#e2e8f0"}
              stroke="#fff" strokeWidth={hover?.code === code ? 2.2 : 1}
              onMouseMove={(e) => {
                const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                setHover({ code, x: e.clientX - r.left, y: e.clientY - r.top });
              }}
              onClick={() => onPick(on ? "" : code)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(on ? "" : code); } }} />
          );
        })}
        {sel && <path d={path(sel)} fill="none" stroke="#0c2448" strokeWidth={3} strokeLinejoin="round" pointerEvents="none" />}
      </svg>
      {hv && hover && (
        <div className="bf-tip" style={{ left: hover.x, top: hover.y }}>
          <b>{hv.commune_name_fr}</b> · {hover.code === focus ? "cliquer pour revenir à la province" : "cliquer pour sa fiche"}
        </div>
      )}
    </div>
  );
}

/**
 * Confidence of a recommendation, from the position quality of the douars it serves (team field geolocation_confidence):
 * share of their people in well-located douars. ≥ 70 % élevée, ≥ 40 % moyenne, else faible. Product reading, not a model.
 */
/** Above this capital cost per person reached, a building is flagged (≈ 10 × the team's balanced 8 M MAD plan, 870 MAD). */
const COST_ALERT = 10000;
type Conf = { level: "high" | "medium" | "low"; label: string; share: number };
function confidenceOf(data: DataBundle, rows: Array<{ code: string; people: number }>): Conf | null {
  const tot = rows.reduce((a, r) => a + r.people, 0);
  if (!rows.length || tot <= 0) return null;
  const hi = rows.reduce((a, r) => a + (data.byCode.get(r.code)?.geolocation_confidence === "high" ? r.people : 0), 0);
  const share = (100 * hi) / tot;
  return share >= 70 ? { level: "high", label: "Confiance élevée", share } : share >= 40 ? { level: "medium", label: "Confiance moyenne", share } : { level: "low", label: "Confiance faible", share };
}
function ConfBadge({ c }: { c: Conf | null }) {
  if (!c) return null;
  return (
    <span className={`bf-conf ${c.level}`} title={`${Math.round(c.share)} % des personnes concernées vivent dans des douars bien localisés (position de l'équipe : confiance « high »). Le reste est approximatif : à vérifier sur le terrain.`}>
      <i />{c.label}
    </span>
  );
}

/** Children 7–12 per douar (contract 1.5.0); older data fall back to population × under-15 share. */
function kidsOf(data: DataBundle): (v: Village) => number {
  if (data.villages.some((v) => v.primary_age_population != null)) return (v) => (v.primary_age_population as number | null) ?? 0;
  return (v) => ((v.population || 0) * ((v.share_under_15 as number | null) ?? 0)) / 100;
}

interface Stats { pop: number; beyondS: number; beyondW: number; kids: number; kidsFar: number; hi: number; n: number }
function stats(vs: Village[], kids: (v: Village) => number, t: number, ts: number): Stats {
  return {
    pop: sum(vs.map((v) => v.population)),
    beyondS: sum(vs.filter((v) => (v.time_health_summer_min as number) > t).map((v) => v.population)),
    beyondW: sum(vs.filter((v) => (v.time_health_winter_min as number) > t).map((v) => v.population)),
    kids: sum(vs.map(kids)),
    kidsFar: Math.floor(sum(vs.filter((v) => (v.time_primary_school_winter_min as number) > ts).map(kids))),
    hi: vs.filter((v) => v.geolocation_confidence === "high").length,
    n: vs.length,
  };
}

function Compare({ name, a, b }: { name: string; a: Array<[string, number]>; b: number[] }) {
  return (
    <section className="bf-cmp">
      <h3>{name} comparée à la province</h3>
      <div className="bf-cmp-g">
        {a.map(([label, x], i) => {
          const mx = Math.max(x, b[i], 1) * 1.15;
          return (
            <div key={label}>
              <div className="bf-cmp-l">{label}</div>
              <div className="bf-bar"><span>{name}</span><i><b style={{ width: `${(100 * x) / mx}%` }} /></i><em>{fmt(x)} %</em></div>
              <div className="bf-bar prov"><span>Province</span><i><b style={{ width: `${(100 * b[i]) / mx}%` }} /></i><em>{fmt(b[i])} %</em></div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default function BriefView() {
  const data = useUI((s) => s.data)!;
  const focus = useUI((s) => s.brief.commune);
  const scen = useUI((s) => s.scen);
  const t = CONFIG.thresholdMin;
  const tLabel = t === 60 ? "1 h" : `${t} min`;
  const ts = CONFIG.scenarios.school.defaults.threshold;

  // Health scenarios for the « what to do » parts, school scenarios for the school recommendation.
  useEffect(() => {
    for (const type of ["health", "school"] as const) {
      if (scen.data[type]) continue;
      loadScenarios(type, data.source)
        .then((d) => setState((s) => ({ scen: { ...s.scen, data: { ...s.scen.data, [type]: d } } })))
        .catch((err) => console.warn("Scénarios introuvables :", err));
    }
  }, [scen.data.health, scen.data.school, data.source]);

  const pick = (code: string) => setState({ brief: { commune: code } });
  const commune: Commune | undefined = focus ? data.communeByCode.get(focus) : undefined;
  const kids = useMemo(() => kidsOf(data), [data]);
  const vs = data.villages.filter((v) => !commune || v.commune_code === commune.commune_code);
  const S = stats(vs, kids, t, ts);
  const P = useMemo(() => stats(data.villages, kids, t, ts), [data, kids, t, ts]);
  const sev = data.severeSummary;
  const top = vs.filter((v) => v.eari_top20 === 1);
  const dd = vs.filter((v) => v.equity_intersection === 1);
  const ddPop = sum(dd.map((v) => v.population));
  const name = commune?.commune_name_fr ?? "";
  const pct = (a: number, b: number) => (100 * a) / (b || 1);
  // Travel times exist for located douars only: shares are over them, the others are named (no position invented).
  const unlocHere = vs.filter((v) => v.geolocation_confidence === "unlocated");
  const unlocPop = sum(unlocHere.map((v) => v.population));
  const locPop = S.pop - unlocPop;

  // Health plans at the current scenario settings (default 8 M MAD, 60 min); the balanced plan is the reference.
  const hc = CONFIG.scenarios.health;
  const budget = scen.type === "health" ? scen.budget : hc.defaults.budget;
  const thr = scen.type === "health" ? scen.threshold : hc.defaults.threshold;
  const d = scen.data.health;
  const plans = plansFor(d, budget, thr);
  const bal = plans.find((p) => p.objective === "balanced");
  const balSites = d && bal ? d.sites.filter((s) => s.plan_id === bal.plan_id) : [];
  const gain = useMemo(() => (bal && balSites.length ? planGains(data, balSites, thr, "health") : null), [bal?.plan_id, data, thr]); // eslint-disable-line react-hooks/exhaustive-deps
  const hereSites = commune ? balSites.filter((s) => s.commune_code === commune.commune_code) : [];
  const herePlans = commune && d ? plans.filter((p) => d.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune.commune_code)) : [];
  const anySite = commune && d ? d.sites.find((s) => herePlans.some((p) => p.plan_id === s.plan_id) && s.commune_code === commune.commune_code) : undefined;
  const codes = new Set(vs.map((v) => v.douar_code));
  const gainHere = gain?.complete
    ? (hereSites.length
      ? sum(gain.gainRows.filter((r) => hereSites.some((s) => String(s.site_id) === r.site)).map((r) => r.people))
      : sum(gain.gainRows.filter((r) => codes.has(r.code)).map((r) => r.people)))
    : null;
  const maxBudget = Math.max(...hc.budgets);
  const atMax = d ? plansFor(d, maxBudget, thr) : [];
  const maxLeft = atMax.length ? Math.min(...atMax.map((p) => Number(p.uncovered_pop_after))) : null;
  const sd = scen.data.school;
  const sb = CONFIG.scenarios.school.defaults.budget;
  const schoolHere = commune && sd ? plansFor(sd, sb, ts).filter((p) => sd.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune.commune_code)) : [];
  const labels = (ps: Plan[]) => ps.map((p) => `« ${CONFIG.objectives[p.objective].label} »`).join(" et ");

  // The scenario computed in « Scénarios » (budget, threshold, objective chosen by the user), if any.
  const my = scen.mode === "custom" && scen.custom && scen.custom.ids.length ? scen.custom : null;
  const mySites = useMemo(() => (my ? candidateSites(data, my.ids, my.type) : []), [my, data]);
  const myEv = useMemo(() => (my ? evaluate(data, my.ids, my.threshold, my.type) : null), [my, data]);
  const isH = my?.type !== "school";
  const unit = isH ? "habitants" : "enfants de 7 à 12 ans";
  const oneSite = isH ? "centre de santé" : "école";
  const manySites = isH ? "centres de santé" : "écoles";
  const objLabel = my?.objective ? CONFIG.objectives[my.objective].label : "";
  const siteName = (id: string | null) => (id ? data.candById.get(id)?.commune_name_fr ?? id : "–");
  const sitesHere = commune ? mySites.filter((s) => s.commune_code === commune.commune_code) : [];
  const gainedHere = myEv && commune ? myEv.gainRows.filter((r) => codes.has(r.code)) : [];
  const gainedHerePeople = sum(gainedHere.map((r) => r.people));
  const servedHere = myEv ? sum(sitesHere.map((s) => myEv.perSite.get(String(s.site_id))?.people ?? 0)) : 0;
  const outHere = myEv && commune ? myEv.rows.filter((r) => codes.has(r.code) && r.st === "out") : [];
  const outHerePeople = sum(outHere.map((r) => r.people));
  const neighbours = [...new Set(gainedHere.map((r) => siteName(r.site)))].join(", ");
  const myCommunes = [...new Set(mySites.map((s) => s.commune_name_fr))].join(", ");

  // Best sites for the selected commune (independent of the scenario): sites, douars linked, budget and threshold.
  const [bestType, setBestType] = useState<ScenType>("health");
  const best = useMemo(() => (commune ? bestSitesForCommune(data, codes, bestType, 3) : []), [commune, data, bestType]); // eslint-disable-line react-hooks/exhaustive-deps
  const bIsH = bestType === "health";
  const cScen = useMemo(() => (commune ? communeScenario(data, codes, bestType, 3) : null), [commune, data, bestType]); // eslint-disable-line react-hooks/exhaustive-deps
  const cRec = cScen && cScen.rec ? cScen.steps[cScen.rec - 1] : null;
  const openCommuneScenario = (st: NonNullable<typeof cRec>) => {
    if (!cScen) return;
    setState((x) => ({ scen: { ...x.scen, type: bestType, mode: "custom", compare: "after",
      custom: { type: bestType, ids: st.ids, budget: st.k * cScen.cost, threshold: cScen.thr, objective: "efficient", origin: { team: false, id: `fiche:${name}`, status: "" } } } }));
    setView("scen");
  };
  const pickSite = (b: (typeof best)[number]) => {
    setState((st) => ({ scen: { ...st.scen, type: bestType, mode: "custom", compare: "after",
      custom: { type: bestType, ids: [b.id], budget: b.cost, threshold: b.thr, objective: "efficient", origin: { team: false, id: `fiche:${name}`, status: "" } } } }));
    setView("scen");
  };

  // « Décision demandée »: the scenario of the user if any, else the team's balanced plan; for a commune, its best site.
  const balConf = gain ? confidenceOf(data, gain.gainRows) : null;
  const myConf = myEv ? confidenceOf(data, myEv.gainRows) : null;
  const best0 = best[0];
  const bestConf = best0 ? confidenceOf(data, best0.links) : null;
  const decision: { ask: string; detail: string; conf: Conf | null; phase: string[] } | null = (() => {
    const verify = (n: number) => `Vérifier sur le terrain la position des douars concernés${n ? ` et localiser les ${fmt(n)} douars sans coordonnées${commune ? " de la commune" : ""}` : ""}.`;
    if (commune) {
      if (my && myEv && sitesHere.length) return {
        ask: `Approuver ${fmtMAD(sitesHere.length * CONFIG.scenarios[my.type].costMad)} pour ${sitesHere.length > 1 ? `${sitesHere.length} ${manySites}` : `${isH ? "un centre de santé" : "une école"}`} à ${name}.`,
        detail: `+${fmt(servedHere)} ${unit} passent sous ${my.threshold} min (scénario retenu, hiver).`, conf: myConf,
        phase: [`Année 1 : études et construction ${sitesHere.length > 1 ? "des sites" : "du site"} (${sitesHere.map((x) => x.site_id).join(", ")}).`, verify(unlocHere.length)],
      };
      if (cScen && cRec) return {
        ask: `Approuver ${fmtMAD(cRec.k * cScen.cost)} pour ${cRec.k > 1 ? `${cRec.k} ${bIsH ? "centres de santé" : "écoles"}` : bIsH ? "un centre de santé" : "une école"} (${cRec.ids.map((id, i) => `${id}, ${cRec.communes[i]}`).join(" ; ")}).`,
        detail: `${fmt(cRec.douars)} douar${cRec.douars > 1 ? "s" : ""} de ${name} sur ${fmt(cScen.need)} passe${cRec.douars > 1 ? "nt" : ""} sous ${cScen.thr} min, +${fmt(cRec.people)} ${bIsH ? "habitants" : "enfants"} (scénario de la commune).`,
        conf: confidenceOf(data, cRec.codes.map((code) => ({ code, people: data.byCode.get(code)?.population || 0 }))),
        phase: ["Année 1 : étude de faisabilité (foncier, accès, personnel) puis construction.", verify(unlocHere.length),
          (cRec.k * cScen.cost) / (cRec.people || 1) > COST_ALERT ? `Attention : ${fmtMAD((cRec.k * cScen.cost) / (cRec.people || 1))} par personne, rapport coût / bénéfice faible : comparer avec une unité mobile ou l'amélioration d'une piste avant de construire.` : "",
          cScen.needPeople - cRec.people > 0 ? `En parallèle : unité mobile d'hiver pour les ${fmt(cScen.needPeople - cRec.people)} ${bIsH ? "habitants" : "enfants"} qui restent au-delà de ${cScen.thr} min.` : ""].filter(Boolean),
      };
      if (best0) return {
        ask: `Approuver ${fmtMAD(best0.cost)} pour ${bIsH ? "un centre de santé" : "une école"} sur le site ${best0.id} (${best0.commune}).`,
        detail: `${fmt(best0.links.length)} douar${best0.links.length > 1 ? "s" : ""} de ${name} relié${best0.links.length > 1 ? "s" : ""}, +${fmt(best0.people)} ${bIsH ? "habitants" : "enfants"} sous ${best0.thr} min (meilleur site pour la commune).`, conf: bestConf,
        phase: ["Année 1 : étude de faisabilité du site (foncier, accès, personnel).", verify(unlocHere.length)],
      };
      return null;
    }
    if (my && myEv) return {
      ask: `Approuver ${fmtMAD(mySites.length * CONFIG.scenarios[my.type].costMad)} pour ${fmt(mySites.length)} ${mySites.length > 1 ? manySites : oneSite} à ${myCommunes}.`,
      detail: `+${fmt(myEv.gainPeople)} ${unit} passent sous ${my.threshold} min en hiver, dont ${fmt(myEv.gainVul)} en double désavantage.`, conf: myConf,
      phase: [`Année 1 : ${mySites.length > 1 ? "les sites les mieux localisés d'abord" : "construction du site"}, étude de faisabilité (foncier, personnel).`, verify(unlocHere.length), myEv.uncAfter > 0 ? `En parallèle : unité mobile d'hiver pour les ${fmt(myEv.uncAfter)} ${unit} qui restent au-delà du seuil.` : ""].filter(Boolean),
    };
    if (bal) return {
      ask: `Approuver ${fmtMAD(budget)} pour ${fmt(bal.sites_selected)} centre${bal.sites_selected > 1 ? "s" : ""} de santé à ${String(bal.selected_communes).split(";").join(", ")}.`,
      detail: `+${fmt(bal.people_reached)} habitants passent sous ${tLabel} en hiver, dont ${fmt(bal.most_vulnerable_newly_covered)} en double désavantage (plan « Équilibré » de l'équipe, CP-SAT).`, conf: balConf,
      phase: ["Année 1 : étude de faisabilité et construction (foncier, personnel).", verify(unlocHere.length), maxLeft != null ? `En parallèle : unité mobile d'hiver et transport pour les zones que les centres n'atteignent pas (${fmt(maxLeft)} personnes restent au-delà d'${tLabel} même à ${fmtMAD(maxBudget)}).` : ""].filter(Boolean),
    };
    return null;
  })();

  // Recommendations, written from the figures above.
  const recs: string[] = [];
  if (my && myEv) {
    if (commune) {
      if (sitesHere.length) recs.push(`Construire ${sitesHere.length > 1 ? `les ${sitesHere.length} ${manySites} prévu${isH ? "s" : "es"}` : isH ? "le centre de santé prévu" : "l'école prévue"} à ${name} (${fmtMAD(sitesHere.length * CONFIG.scenarios[my.type].costMad)}) : ${fmt(servedHere)} ${unit} passent sous ${my.threshold} min.`);
      else if (gainedHere.length) recs.push(`Pas de ${oneSite} à ${name} dans ce scénario, mais ${fmt(gainedHere.length)} douar${gainedHere.length > 1 ? "s" : ""} (${fmt(gainedHerePeople)} ${unit}) passe${gainedHere.length > 1 ? "nt" : ""} sous ${my.threshold} min grâce au site de ${neighbours}.`);
      else if (outHere.length) recs.push(`Ce scénario ne rapproche aucun douar de ${name} : ${fmt(outHerePeople)} ${unit} restent au-delà de ${my.threshold} min, prévoir des services mobiles.`);
      else recs.push(`Tous les douars localisés de ${name} sont déjà à moins de ${my.threshold} min : pas de besoin à ce seuil.`);
    } else {
      recs.push(`Adopter le scénario « ${objLabel} » : ${fmt(mySites.length)} ${mySites.length > 1 ? manySites : oneSite} (${fmtMAD(mySites.length * CONFIG.scenarios[my.type].costMad)}) à ${myCommunes} ; +${fmt(myEv.gainPeople)} ${unit} passent sous ${my.threshold} min, dont ${fmt(myEv.gainVul)} en double désavantage.`);
      if (myEv.uncAfter > 0) recs.push(`Avec ce scénario, ${fmt(myEv.uncAfter)} ${unit} restent au-delà de ${my.threshold} min : prévoir aussi des services mobiles et du transport.`);
    }
  } else if (commune) {
    if (anySite) recs.push(`Construire le centre de santé proposé à ${name} (${fmtMAD(anySite.cost_mad)}), présent dans ${herePlans.length > 1 ? "les plans" : "le plan"} ${labels(herePlans)}.`);
    else if (S.beyondW > 0) recs.push(`Aucun des trois plans à ${fmtMAD(budget)} ne propose de centre ici : prévoir des services mobiles pour les ${fmt(S.beyondW)} habitants à plus d'${tLabel} en hiver.`);
    else recs.push(`Tous les habitants sont à moins d'${tLabel} d'un centre de santé en hiver : pas de nouveau centre prioritaire ici.`);
  } else {
    if (bal) recs.push(`Choisir l'un des trois plans à ${fmtMAD(budget)} : le plan « Équilibré » rapproche ${fmt(bal.people_reached)} habitants, dont ${fmt(bal.most_vulnerable_newly_covered)} en double désavantage.`);
    if (maxLeft != null) recs.push(`Même à ${fmtMAD(maxBudget)}, ${fmt(maxLeft)} personnes restent au-delà d'${tLabel} : prévoir aussi des services mobiles et du transport.`);
  }
  if (S.n - S.hi > 0) recs.push(`Vérifier sur le terrain les douars à position approximative (${fmt(pct(S.n - S.hi, S.n))} % des douars ${commune ? "de la commune" : "du pilote"}).`);
  if (S.kidsFar > 0) recs.push(`École : ${fmt(S.kidsFar)} enfants de 7 à 12 ans à plus de ${ts} min${schoolHere.length ? ` ; un site d'école est proposé ici (plan ${labels(schoolHere)})` : ""} ; à suivre avec la délégation.`);

  const order = (a: Village, b: Village) => (a.eari_rank ?? a.isolation_rank ?? 1e9) - (b.eari_rank ?? b.isolation_rank ?? 1e9);
  const rows = [...vs].sort(order).slice(0, 5);
  const topCommunes = [...data.communes].sort((a, b) => a.r1_priority_rank - b.r1_priority_rank).slice(0, 5);

  const mail = () => {
    const where = commune ? `Commune de ${name}` : "Province de Chefchaouen";
    const body = [
      `RifAccess · Fiche décideur · ${where}`, "",
      `Habitants à plus d'${tLabel} d'un centre de santé : ${fmt(S.beyondS)} en été, ${fmt(S.beyondW)} en hiver (${fmt(pct(S.beyondW, locPop))} % de la population des douars localisés).`,
      ...(unlocHere.length ? [`${fmt(unlocHere.length)} douars sans coordonnées (${fmt(unlocPop)} hab.) ne sont pas comptés : temps de trajet non calculé.`] : []),
      `Douars prioritaires : ${fmt(top.length)}, dont ${fmt(dd.length)} en double désavantage (${fmt(ddPop)} hab.).`,
      ...(my && myEv ? ["", `Scénario retenu : ${fmt(mySites.length)} ${mySites.length > 1 ? manySites : oneSite}, ${fmtMAD(my.budget)}, seuil ${my.threshold} min${objLabel ? `, objectif ${objLabel}` : ""} → +${fmt(myEv.gainPeople)} ${unit} sous le seuil.`] : []),
      ...(decision ? ["", `Décision demandée : ${decision.ask}`, decision.detail, ...(decision.conf ? [`${decision.conf.label} (${Math.round(decision.conf.share)} % des personnes concernées dans des douars bien localisés).`] : []), ...decision.phase.map((x) => `- ${x}`)] : []),
      "", "Ce que nous recommandons :", ...recs.map((r, i) => `${i + 1}. ${r}`),
      "", "Sources : HCP 2024, OpenStreetMap, Copernicus DEM, MENPS, moteur d'accès RifAccess.",
    ].join("\n");
    window.location.href = `mailto:?subject=${encodeURIComponent(`RifAccess · ${where}`)}&body=${encodeURIComponent(body)}`;
  };

  return (
    <section className="brief brief-only" id="brief">
      <div className="bf">
        <aside className="bf-pick no-print">
          <h2>Choisir une commune sur la carte</h2>
          <p>Cliquez une commune pour afficher sa fiche.</p>
          <CommuneMap data={data} focus={focus} onPick={pick} />
          <div className="bf-ramp"><span>Indice moyen</span><i /><span>élevé</span></div>
          <div className="bf-selbar">
            {commune ? <span><b>{name}</b> sélectionnée</span> : <span><b>Province entière</b></span>}
            {commune && <button onClick={() => pick("")}>↺ Province entière</button>}
          </div>
          <button className="bf-cta" onClick={() => window.print()}>Imprimer / PDF</button>
          <button className="bf-out" onClick={mail}>Envoyer par e-mail</button>
        </aside>

        <article className="bf-sheet">
          <header className="bf-head">
            <div>
              <div className="bf-kick">Fiche décideur · Province de Chefchaouen</div>
              <h1>{commune ? `Commune de ${name}` : "Province de Chefchaouen"}</h1>
            </div>
            <div className="bf-meta">
              {fmt(S.n)} douars · {fmt(S.pop)} habitants<br />
              {commune ? <>{commune.r1_priority_rank === 1 ? "1re" : `${commune.r1_priority_rank}ᵉ`} commune la plus prioritaire sur {data.communes.length}</> : <>{data.communes.length} communes rurales du pilote</>}
            </div>
          </header>

          {my && myEv ? (
            <div className="bf-scen">
              <div>
                <span className="bf-scen-k">Scénario retenu</span>
                <b>{fmt(mySites.length)} {mySites.length > 1 ? manySites : oneSite} · {fmtMAD(my.budget)} · seuil {my.threshold} min{objLabel ? ` · ${objLabel}` : ""}</b>
                <small>{my.origin?.team ? `Plan de l'équipe (solveur CP-SAT, ${my.origin.id})` : my.origin?.id?.startsWith("fiche:") ? `Site choisi depuis la fiche de ${my.origin.id.slice(6)}` : "Calculé avec les règles du solveur de l'équipe"} · matrice site → douar, hiver</small>
              </div>
              <button className="bf-scen-b no-print" onClick={() => setView("scen")}>Modifier ce scénario</button>
            </div>
          ) : (
            <div className="bf-scen empty no-print">
              <div><b>Aucun scénario calculé</b><small>La fiche montre le plan « Équilibré » de l&apos;équipe. Calcule ton propre scénario (budget, seuil, objectif) pour l&apos;afficher ici.</small></div>
              <button className="bf-scen-b" onClick={() => setView("scen")}>Créer un scénario</button>
            </div>
          )}

          {decision && (
            <section className="bf-decide">
              <div className="bf-decide-top">
                <span className="bf-decide-k">Décision demandée</span>
                <ConfBadge c={decision.conf} />
              </div>
              <p className="bf-decide-ask">{decision.ask}</p>
              <p className="bf-decide-det">{decision.detail}</p>
              <ol className="bf-decide-ph">{decision.phase.map((x) => <li key={x}>{x}</li>)}</ol>
              <small className="bf-decide-note">Coût de construction seul : le personnel et le fonctionnement annuel sont à ajouter.</small>
            </section>
          )}

          <div className="bf-kpis">
            <div className="bf-k red">
              <div className="bf-kl">Habitants à plus d&apos;{tLabel} d&apos;un centre de santé</div>
              <div className="bf-flow">Été {fmt(S.beyondS)} → <b>{fmt(S.beyondW)}</b> en hiver</div>
              <small>{fmt(pct(S.beyondW, locPop))} % de la population des douars localisés{!commune && sev ? ` · ${fmt(sev.pop_beyond_60.severe)} par neige forte` : ""}</small>
              {unlocHere.length > 0 && <small className="bf-unloc">+ {fmt(unlocHere.length)} douar{unlocHere.length > 1 ? "s" : ""} sans coordonnées ({fmt(unlocPop)} hab.) : temps non calculé, non comptés</small>}
            </div>
            <div className="bf-k">
              <div className="bf-kl">Douars prioritaires</div>
              <div className="bf-n">{fmt(top.length)}</div>
              <small>dont {fmt(dd.length)} très isolés et vulnérables ({fmt(ddPop)} hab.)</small>
            </div>
            <div className="bf-k green">
              {my && myEv ? (
                commune ? (
                  sitesHere.length ? (
                    <><div className="bf-kl">{sitesHere.length > 1 ? `${fmt(sitesHere.length)} ${manySites} prévus` : `${isH ? "Centre de santé prévu" : "École prévue"}`} à {name}</div><div className="bf-n">+{fmt(servedHere)}</div><small>{unit} passent sous {my.threshold} min grâce {sitesHere.length > 1 ? "à ces sites" : "à ce site"}</small></>
                  ) : (
                    <><div className="bf-kl">Scénario · {fmtMAD(my.budget)}</div><div className="bf-n">{gainedHerePeople ? `+${fmt(gainedHerePeople)}` : "0"}</div><small>{gainedHerePeople ? `${unit} de la commune passent sous ${my.threshold} min (site voisin)` : "aucun site proche : la commune n'y gagne pas"}</small></>
                  )
                ) : (
                  <><div className="bf-kl">Scénario · {fmtMAD(my.budget)} · {my.threshold} min</div><div className="bf-n">+{fmt(myEv.gainPeople)}</div><small>{unit} passent sous {my.threshold} min, dans {fmt(myEv.gainRows.length)} douars, dont {fmt(myEv.gainVul)} en double désavantage</small></>
                )
              ) : commune ? (
                hereSites.length ? (
                  <><div className="bf-kl">Centre proposé à {name}</div><div className="bf-n">{gainHere != null ? `+${fmt(gainHere)}` : fmtMAD(hereSites[0].cost_mad)}</div><small>habitants sous {tLabel} (plan équilibré)</small></>
                ) : (
                  <><div className="bf-kl">Plan équilibré · {fmtMAD(budget)}</div><div className="bf-n">{gainHere != null ? `+${fmt(gainHere)}` : "–"}</div><small>{gainHere ? `habitants de la commune passent sous ${tLabel}` : "aucun site proposé ici : la commune n'y gagne pas"}</small></>
                )
              ) : (
                <><div className="bf-kl">Plan équilibré · {fmtMAD(budget)}</div><div className="bf-n">{bal ? `+${fmt(bal.people_reached)}` : "–"}</div><small>{bal ? `habitants sous ${tLabel}, dont ${fmt(bal.most_vulnerable_newly_covered)} en double désavantage` : "chargement des scénarios…"}</small></>
              )}
            </div>
          </div>

          <div className="bf-cols">
            <section>
              <h3>{commune ? `Les douars les plus prioritaires de ${name}` : "Les communes les plus prioritaires"}</h3>
              {commune ? (
                <table className="bf-t">
                  <thead><tr><th>Douar</th><th className="num">Habitants</th><th className="num">Santé, hiver</th><th className="num">Indice</th></tr></thead>
                  <tbody>
                    {rows.map((v) => (
                      <tr key={v.douar_code} className="bf-row" onClick={() => { setView("map"); selectDouar(v.douar_code); }} title="Voir ce douar sur la carte">
                        <td dir="rtl" className="ar">{v.douar_name_ar}</td>
                        <td className="num">{fmt(v.population)}</td>
                        <td className="num">{hm(v.time_health_winter_min)}</td>
                        <td className="num idx">{fmt(v.eari ?? v.isolation_score_winter)}{v.equity_intersection === 1 && <i title="Double désavantage">◆</i>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <table className="bf-t">
                  <thead><tr><th>Commune</th><th className="num">Hab. &gt; {tLabel}</th><th className="num">Part</th><th className="num">Indice moyen</th></tr></thead>
                  <tbody>
                    {topCommunes.map((c) => (
                      <tr key={c.commune_code} className="bf-row" onClick={() => pick(c.commune_code)} title="Ouvrir la fiche de cette commune">
                        <td>{c.commune_name_fr}</td>
                        <td className="num">{fmt(c.population_beyond_60_winter)}</td>
                        <td className="num">{fmt(100 - Number(c.pct_covered_60_winter))} %</td>
                        <td className="num idx">{fmt(c.mean_eari)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
            <section>
              <h3>Ce que nous recommandons</h3>
              <ol className="bf-recs">{recs.map((r) => <li key={r}>{r}</li>)}</ol>
            </section>
          </div>

          {commune && (
            <section className="bf-cmp bf-cscen">
              <div className="bf-best-h">
                <h3>Scénario pour {name}</h3>
                <div className="bf-best-seg no-print" role="group">
                  {(["health", "school"] as ScenType[]).map((t) => (
                    <button key={t} className={bestType === t ? "on" : ""} aria-pressed={bestType === t} onClick={() => setBestType(t)}>{t === "health" ? "Centre de santé" : "École"}</button>
                  ))}
                </div>
              </div>
              {cScen && cScen.steps.length ? (
                <>
                  <p className="bf-best-p">
                    Aujourd&apos;hui, {fmt(cScen.need)} douar{cScen.need > 1 ? "s" : ""} localisé{cScen.need > 1 ? "s" : ""} de {name} ({fmt(cScen.needPeople)} {bIsH ? "habitants" : "enfants"}) {cScen.need > 1 ? "sont" : "est"} au-delà de {cScen.thr} min
                    {cScen.thr !== (bIsH ? 60 : 15) ? <> : c&apos;est à ce seuil qu&apos;un plan relie le plus de monde (à {bIsH ? "60" : "15"} min : +{fmt(cScen.refPeople ?? 0)} seulement)</> : null}.
                    Sites ajoutés un par un, parmi les sites candidats de l&apos;équipe, pour relier le plus de douars de la commune.
                  </p>
                  <table className="bf-t">
                    <thead><tr><th>Option</th><th className="num">Budget</th><th className="num">Seuil</th><th>Sites</th><th className="num">Douars reliés</th><th className="num">{bIsH ? "Habitants" : "Enfants"}</th><th className="num">Coût / pers.</th><th></th></tr></thead>
                    <tbody>
                      {cScen.steps.map((st) => (
                        <tr key={st.k} className={st.k === cScen.rec ? "bf-rec" : ""}>
                          <td><b>{st.k} site{st.k > 1 ? "s" : ""}</b>{st.k === cScen.rec && <span className="bf-rec-tag">recommandé</span>}</td>
                          <td className="num">{fmtMAD(st.k * cScen.cost)}</td>
                          <td className="num">{cScen.thr} min</td>
                          <td>{st.ids.map((id, i) => <div key={id}>{st.communes[i]} <span className="muted">{id}</span></div>)}</td>
                          <td className="num">{fmt(st.douars)} / {fmt(cScen.need)}</td>
                          <td className="num">+{fmt(st.people)}</td>
                          <td className={`num${(st.k * cScen.cost) / (st.people || 1) > COST_ALERT ? " bf-costly" : ""}`}>{st.people ? fmtMAD((st.k * cScen.cost) / st.people) : "–"}</td>
                          <td className="no-print"><button className="bf-scen-b" onClick={() => openCommuneScenario(st)}>Voir</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="bf-scen-sum">
                    Option recommandée : la dernière où un site de plus apporte encore au moins 10 % des {bIsH ? "habitants" : "enfants"} au-delà du seuil.
                    {cRec && cScen.needPeople - cRec.people > 0 ? ` Restent au-delà : ${fmt(cScen.needPeople - cRec.people)} ${bIsH ? "habitants" : "enfants"}.` : ""}
                  </p>
                </>
              ) : <p className="muted">{cScen && cScen.need === 0 ? `Tous les douars localisés de ${name} sont déjà sous ${bIsH ? "1 h" : "15 min"} : pas de construction nécessaire.` : `Aucun site candidat ne rapproche un douar de ${name} sous 120 min : prévoir des services mobiles ou du transport.`}</p>}
            </section>
          )}

          {commune && (
            <section className="bf-cmp bf-best">
              <div className="bf-best-h">
                <h3>Meilleurs sites pour {name}, un par un</h3>
              </div>
              <p className="bf-best-p">
                Parmi les sites candidats de l&apos;équipe, ceux qui relient le plus de douars de {name} : douars au-delà du seuil
                aujourd&apos;hui et en deçà avec le site (hiver). Pour chaque site : le seuil nécessaire (de {bIsH ? "60" : "15"} à 120 min) et le budget pour le construire.
              </p>
              {best.length ? (
                <div className="bf-best-g">
                  {best.map((b, i) => (
                    <div key={b.id} className="bf-best-c">
                      <div className="bf-best-top">
                        <span className="bf-best-r">{i + 1}</span>
                        <div><b>{b.commune}</b> <span className="muted">{b.id}</span>{b.communeCode !== commune.commune_code && <small className="muted"> · site dans une commune voisine</small>}<div><ConfBadge c={confidenceOf(data, b.links)} /></div></div>
                      </div>
                      <div className="bf-best-n">
                        <div><b>{fmt(b.links.length)}</b><small>douar{b.links.length > 1 ? "s" : ""} relié{b.links.length > 1 ? "s" : ""}</small></div>
                        <div><b>+{fmt(b.people)}</b><small>{bIsH ? "habitants" : "enfants 7-12 ans"}</small></div>
                        <div><b>{fmtMAD(b.cost)}</b><small>budget (1 {bIsH ? "centre" : "école"})</small></div>
                        <div><b>{b.thr} min</b><small>seuil nécessaire</small></div>
                      </div>
                      <ul className="bf-best-l">
                        {b.links.slice(0, 6).map((l) => (
                          <li key={l.code} onClick={() => { setView("map"); selectDouar(l.code); }} title="Voir ce douar sur la carte">
                            <span dir="rtl" className="ar">{data.byCode.get(l.code)?.douar_name_ar ?? l.code}</span>
                            <span className="muted">{fmt(l.people)}</span>
                            <span>{hm(l.before)} → <b>{hm(l.after)}</b>{l.vul && <i title="Double désavantage"> ◆</i>}</span>
                          </li>
                        ))}
                        {b.links.length > 6 && <li className="muted">et {fmt(b.links.length - 6)} autre{b.links.length - 6 > 1 ? "s" : ""}</li>}
                      </ul>
                      <button className="bf-scen-b no-print" onClick={() => pickSite(b)}>Voir ce scénario</button>
                    </div>
                  ))}
                </div>
              ) : <p className="muted">Aucun site candidat ne rapproche un douar de {name} au-delà de {bIsH ? "1 h" : "15 min"} sous un seuil de 120 min au plus : soit tous les douars localisés sont déjà proches, soit il faut des services mobiles ou du transport.</p>}
            </section>
          )}

          {my && myEv && !commune && (
            <section className="bf-cmp">
              <h3>Le scénario : {fmt(mySites.length)} {mySites.length > 1 ? "sites retenus" : "site retenu"}</h3>
              <table className="bf-t">
                <thead><tr><th>Site</th><th>Confiance</th><th className="num">Douars desservis</th><th className="num">{isH ? "Habitants" : "Enfants"} gagnés</th><th className="num">dont ◆</th><th>Terrain</th></tr></thead>
                <tbody>
                  {mySites.map((st) => {
                    const sh = myEv.perSite.get(String(st.site_id));
                    const fl = siteFlags(data.siteConstraints.get(String(st.site_id)));
                    const warn = fl.filter((f) => f.level === "warn");
                    return (
                      <tr key={st.site_id} className="bf-row" onClick={() => pick(st.commune_code)} title="Ouvrir la fiche de cette commune">
                        <td><b>{st.commune_name_fr}</b> <span className="muted">{st.site_id}</span></td>
                        <td><ConfBadge c={confidenceOf(data, myEv.gainRows.filter((r) => r.site === String(st.site_id)))} /></td>
                        <td className="num">{fmt(sh?.douars ?? 0)}</td>
                        <td className="num">+{fmt(sh?.people ?? 0)}</td>
                        <td className="num">{sh?.vul ? "+" + fmt(sh.vul) : "0"}</td>
                        <td>{warn.length ? <span className="sc-ko">⚠ {warn.map((f) => f.text).join(", ")}</span> : <span className="sc-ok">✓ {fl.length ? "éligible" : "sans contrainte"}</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>
          )}
          {my && myEv && commune && (
            <section className="bf-cmp">
              <h3>Ce que le scénario apporte à {name}</h3>
              {gainedHere.length ? (
                <table className="bf-t">
                  <thead><tr><th>Douar</th><th className="num">{isH ? "Habitants" : "Enfants"}</th><th className="num">Avant</th><th className="num">Après</th><th>Grâce au site de</th></tr></thead>
                  <tbody>
                    {gainedHere.slice(0, 8).map((r) => (
                      <tr key={r.code} className="bf-row" onClick={() => { setView("map"); selectDouar(r.code); }} title="Voir ce douar sur la carte">
                        <td dir="rtl" className="ar">{data.byCode.get(r.code)?.douar_name_ar ?? r.code}</td>
                        <td className="num">{fmt(r.people)}</td>
                        <td className="num">{hm(r.before)}</td>
                        <td className="num"><b>{hm(r.after)}</b></td>
                        <td>{siteName(r.site)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="muted">Aucun douar de {name} ne passe sous {my.threshold} min avec ce scénario.</p>}
              <p className="bf-scen-sum">
                {fmt(gainedHere.length)} douar{gainedHere.length > 1 ? "s" : ""} gagne{gainedHere.length > 1 ? "nt" : ""} l&apos;accès ({fmt(gainedHerePeople)} {unit}){gainedHere.length > 8 ? ` · 8 premiers affichés` : ""} ·{" "}
                {fmt(outHere.length)} douar{outHere.length > 1 ? "s" : ""} reste{outHere.length > 1 ? "nt" : ""} au-delà de {my.threshold} min ({fmt(outHerePeople)} {unit}).
              </p>
            </section>
          )}

          {commune ? (
            <Compare name={name}
              a={[[`Habitants à plus d'${tLabel} (santé, hiver)`, pct(S.beyondW, locPop)], [`Enfants à plus de ${ts} min (école)`, pct(S.kidsFar, S.kids)], ["Douars bien localisés", pct(S.hi, S.n)]]}
              b={[pct(P.beyondW, P.pop - sum(data.villages.filter((v) => v.geolocation_confidence === "unlocated").map((v) => v.population))), pct(P.kidsFar, P.kids), pct(P.hi, P.n)]} />
          ) : my ? null : (
            <section className="bf-cmp">
              <h3>Les trois plans à {fmtMAD(budget)}, seuil {thr} min</h3>
              {plans.length ? (
                <table className="bf-t">
                  <thead><tr><th>Plan</th><th className="num">Atteintes</th><th className="num">dont ◆</th><th className="num">Coût / pers.</th><th>Communes</th><th>Terrain</th></tr></thead>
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
              ) : <p className="muted">{d ? "Scénarios non disponibles." : "Chargement des scénarios…"}</p>}
            </section>
          )}

          <footer className="bf-src">
            Sources : HCP 2024, OpenStreetMap, Copernicus DEM, MENPS, moteur d&apos;accès RifAccess. Résultats vérifiés sur données, pas encore sur le terrain.
          </footer>
        </article>
      </div>
    </section>
  );
}
