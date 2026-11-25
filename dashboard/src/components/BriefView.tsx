"use client";
// Fiche de synthèse: one printable A4 page for a decision maker (province or one commune).
import { useEffect, useMemo } from "react";
import { CONFIG } from "@/lib/config";
import { loadScenarios } from "@/lib/data";
import { fmt, fmtMAD, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import { ASSUMPTIONS, CAVEATS } from "@/lib/texts";
import type { DataBundle } from "@/lib/types";
import { plansFor } from "./ScenariosView";

function MiniMap({ data, focus }: { data: DataBundle; focus: string }) {
  const W = 380, H = 300, pad = 10;
  const vs = data.villages;
  const lon0 = Math.min(...vs.map((v) => v.lon)), lon1 = Math.max(...vs.map((v) => v.lon));
  const lat0 = Math.min(...vs.map((v) => v.lat)), lat1 = Math.max(...vs.map((v) => v.lat));
  const kx = Math.cos((((lat0 + lat1) / 2) * Math.PI) / 180);
  const sc = Math.min((W - 2 * pad) / ((lon1 - lon0) * kx), (H - 2 * pad) / (lat1 - lat0));
  const px = (lon: number) => (pad + (lon - lon0) * kx * sc).toFixed(1);
  const py = (lat: number) => (H - pad - (lat - lat0) * sc).toFixed(1);
  const polys = (data.communeGeo?.features ?? []).filter((f) => f.properties.in_pilot).map((f) => {
    const coords: number[][][][] = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    const d = coords.map((poly) => poly.map((ring) => "M" + ring.map(([x, y]) => `${px(x)},${py(y)}`).join("L") + "Z").join("")).join("");
    const on = !!focus && f.properties.commune_code === focus;
    return <path key={f.properties.commune_code} d={d} fill={on ? "#dbeafe" : "#f8fafc"} stroke={on ? "#2563eb" : "#cbd5e1"} strokeWidth={on ? 2 : 0.8} />;
  });
  const dots = [...vs].sort((a, b) => (a.isolation_score_winter ?? 0) - (b.isolation_score_winter ?? 0)).map((v) => (
    <circle key={v.douar_code} cx={px(v.lon)} cy={py(v.lat)} r={(1.2 + Math.sqrt(v.population || 0) / 14).toFixed(1)} fill={v.level.color} opacity={focus && v.commune_code !== focus ? 0.25 : 0.9} />
  ));
  return <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Carte des douars par niveau d'isolement">{polys}{dots}</svg>;
}

export default function BriefView() {
  const data = useUI((s) => s.data)!;
  const focus = useUI((s) => s.brief.commune);
  const scen = useUI((s) => s.scen);
  const t = CONFIG.thresholdMin;

  // The "what to do" block uses the health scenarios.
  useEffect(() => {
    if (scen.data.health) return;
    loadScenarios("health", data.source)
      .then((d) => setState((s) => ({ scen: { ...s.scen, data: { ...s.scen.data, health: d } } })))
      .catch((err) => console.warn("Scénarios introuvables :", err));
  }, [scen.data.health, data.source]);

  const commune = focus ? data.communeByCode.get(focus) : undefined;
  const vs = data.villages.filter((v) => !focus || v.commune_code === focus);
  const pop = sum(vs.map((v) => v.population)) || 1;
  const beyondW = sum(vs.filter((v) => (v.time_health_winter_min as number) > t).map((v) => v.population));
  const beyondS = sum(vs.filter((v) => (v.time_health_summer_min as number) > t).map((v) => v.population));
  const iso = vs.filter((v) => v.isolated_flag_winter === 1);
  const hi = vs.filter((v) => v.geolocation_confidence === "high").length;
  const today = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);

  // Health scenario at the current scenario settings (default 8 M / 60 min).
  const hc = CONFIG.scenarios.health;
  const budget = scen.type === "health" ? scen.budget : hc.defaults.budget;
  const thr = scen.type === "health" ? scen.threshold : hc.defaults.threshold;
  const d = scen.data.health;
  const plans = plansFor(d, budget, thr);
  const inCommune = commune && d ? plans.filter((p) => d.sites.some((s) => s.plan_id === p.plan_id && s.commune_code === commune.commune_code)) : [];
  const sev = data.severeSummary;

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
            <div className="scope">{commune ? `Commune de ${commune.commune_name_fr}` : "Province de Chefchaouen · 27 communes rurales"}</div>
          </div>
          <div className="meta">{today}<br />Données : contrat v{data.manifest.schema_version}</div>
        </header>
        <section className="kpis">
          <div><b>{fmt(pop)}</b><span>habitants (ruraux)</span></div>
          <div className="red"><b>{fmt(beyondW)}</b><span>à plus de {t} min d&apos;un centre de santé en hiver ({fmt((100 * beyondW) / pop, 1)} %)</span></div>
          <div><b>{fmt(iso.length)} / {fmt(vs.length)}</b><span>douars isolés en hiver</span></div>
          <div><b>×{beyondS ? fmt(beyondW / beyondS, 1) : "–"}</b><span>hors seuil : hiver vs été ({fmt(beyondS)}){!focus && sev ? ` · neige forte : ${fmt(sev.pop_beyond_60.severe)}` : ""}</span></div>
        </section>
        <section className="cols">
          <div>
            <h2>Où se trouve l&apos;enclavement</h2>
            <MiniMap data={data} focus={focus} />
            <div className="mlg">{CONFIG.levels.map((l) => <span key={l.id}><i style={{ background: l.color }} />{l.label}</span>)}</div>
          </div>
          <div>
            <h2>{commune ? "Douars les plus isolés" : "Communes prioritaires (R1)"}</h2>
            {commune ? (
              <table className="bt">
                <thead><tr><th>Douar</th><th className="num">Hab.</th><th className="num">Santé ❄</th><th className="num">Score</th><th>Conf.</th></tr></thead>
                <tbody>
                  {[...vs].sort((a, b) => (a.isolation_rank ?? 1e9) - (b.isolation_rank ?? 1e9)).slice(0, 8).map((v) => (
                    <tr key={v.douar_code}>
                      <td dir="rtl" className="ar">{v.douar_name_ar}</td><td className="num">{fmt(v.population)}</td>
                      <td className={`num${(v.time_health_winter_min as number) > t ? " over" : ""}`}>{fmt(v.time_health_winter_min)} min</td>
                      <td className="num">{fmt(v.isolation_score_winter)}</td><td>{CONFIG.confidenceLabels[v.geolocation_confidence]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <table className="bt">
                <thead><tr><th>#</th><th>Commune</th><th className="num">Hab. &gt; {t} min</th><th className="num">Couverts hiver</th><th className="num">Couverts été</th></tr></thead>
                <tbody>
                  {[...data.communes].sort((a, b) => a.r1_priority_rank - b.r1_priority_rank).slice(0, 6).map((c) => (
                    <tr key={c.commune_code}>
                      <td>{c.r1_priority_rank}</td><td>{c.commune_name_fr}</td><td className="num">{fmt(c.population_beyond_60_winter)}</td>
                      <td className="num">{fmt(c.pct_covered_60_winter)} %</td><td className="num">{fmt(c.pct_covered_60_summer)} %</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {commune && <p className="bn">Priorité R1 : {commune.r1_priority_rank}/{data.communes.length} · {fmt(commune.pct_covered_60_winter)} % de la population à moins de {t} min en hiver, {fmt(commune.pct_covered_60_summer)} % en été.</p>}
          </div>
        </section>
        <section>
          <h2>Que faire : trois options d&apos;investissement</h2>
          {plans.length ? (
            <>
              <table className="bt">
                <thead><tr><th>Plan</th><th className="num">Personnes atteintes</th><th className="num">dont vulnérables</th><th className="num">Coût / pers.</th><th>Sites</th></tr></thead>
                <tbody>
                  {plans.map((p) => (
                    <tr key={p.plan_id}>
                      <td><b>{CONFIG.objectives[p.objective].label}</b></td><td className="num">+{fmt(p.people_reached)}</td>
                      <td className="num">{p.most_vulnerable_newly_covered ? "+" + fmt(p.most_vulnerable_newly_covered) : "0"}</td>
                      <td className="num">{fmtMAD(p.cost_per_person_mad)}</td><td>{String(p.selected_communes).split(";").join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="bn">
                Budget {fmtMAD(budget)}, seuil {thr} min en hiver, centres de santé.{" "}
                {commune
                  ? (inCommune.length
                    ? `Un site est proposé dans cette commune par le(s) plan(s) : ${inCommune.map((p) => CONFIG.objectives[p.objective].label.toLowerCase()).join(", ")}.`
                    : "Aucun des trois plans ne propose de site dans cette commune à ce budget.")
                  : "Les trois plans sont un compromis : plus de personnes atteintes, ou plus de personnes vulnérables atteintes. Le choix revient au décideur."}
              </p>
            </>
          ) : <p className="bn">{d ? "Scénarios non disponibles." : "Chargement des scénarios…"}</p>}
        </section>
        <section className="cols small">
          <div><h2>Hypothèses</h2><ul>{ASSUMPTIONS.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h2>Limites</h2><ul>{CAVEATS.map((x) => <li key={x}>{x}</li>)}</ul></div>
        </section>
        <footer className="pf">
          Sources : HCP RGPH 2024, OpenStreetMap, Copernicus DEM 30 m, WorldPop 2024, ERA5. {fmt((100 * hi) / (vs.length || 1))} % des douars de ce périmètre ont une géolocalisation de confiance haute. Outil d&apos;aide à la décision : il explique, le décideur choisit.
        </footer>
      </article>
    </section>
  );
}
