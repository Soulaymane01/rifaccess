"use client";
import { CONFIG } from "@/lib/config";
import { fmt, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import type { Village } from "@/lib/types";

const SEASON_TXT = { summer: "en été", winter: "en hiver", severe: "par neige forte" } as const;

/**
 * "Qui est enclavé ?" — population share per level, for the visible confidence classes.
 * Winter: levels of the team's EARI index (winter only). Summer / heavy snow: travel time to the nearest
 * health centre for that season (team's Stage 05 access engine), with the 60-min threshold of the method.
 */
export default function DistPanel() {
  const data = useUI((s) => s.data)!;
  const conf = useUI((s) => s.conf);
  const open = useUI((s) => s.distOpen);
  const season = useUI((s) => s.season);
  const vis = data.villages.filter((v) => conf.includes(v.geolocation_confidence));
  const winter = season === "winter";
  const field = CONFIG.indicators.health.field as Record<string, string>;
  const time = (v: Village) => v[field[season]] as number | null | undefined;
  const known = winter ? vis : vis.filter((v) => time(v) != null);
  const total = sum(known.map((v) => v.population)) || 1;
  const thr = CONFIG.thresholdMin;

  const timeLevels = [
    { id: "t4", label: "Plus de 2 h", color: CONFIG.rampColors[3], test: (t: number) => t > 120 },
    { id: "t3", label: "1 h à 2 h", color: CONFIG.rampColors[2], test: (t: number) => t > thr },
    { id: "t2", label: "30 min à 1 h", color: CONFIG.rampColors[1], test: (t: number) => t > 30 },
    { id: "t1", label: "Moins de 30 min", color: CONFIG.rampColors[0], test: () => true },
  ];
  const rows = winter
    ? CONFIG.levels.map((l) => {
      const vs = vis.filter((v) => v.level.id === l.id);
      return { id: l.id, label: l.label, color: l.color, pop: sum(vs.map((v) => v.population)), n: vs.length };
    })
    : timeLevels.map((l) => {
      const vs = known.filter((v) => timeLevels.find((x) => x.test(time(v) as number))!.id === l.id);
      return { id: l.id, label: l.label, color: l.color, pop: sum(vs.map((v) => v.population)), n: vs.length };
    });
  const iso = rows[0].pop + rows[1].pop;
  // EARI share, worded so it is not confused with the headline (people beyond 1 h, travel time).
  const what = winter ? "vit dans un douar classé isolé" : `à plus d'1 h d'un centre de santé`;
  const sub = winter ? "indice EARI (20 % les plus enclavés) · douars localisés" : `temps de trajet ${SEASON_TXT[season]} · douars localisés`;
  const title = winter
    ? "Part de la population dans les douars isolés ou très isolés (top 20 % de l'indice EARI, calculé pour l'hiver)."
    : `Part de la population à plus de ${thr} min du centre de santé le plus proche ${SEASON_TXT[season]} (moteur d'accès de l'équipe, étape 05).`;

  if (!open) {
    return (
      <section className="glass dist map-only mini" id="dist">
        <button className="mini-btn" aria-expanded={false} onClick={() => setState({ distOpen: true })} title={title}>
          <b className="big">{fmt((100 * iso) / total)}&nbsp;%</b>
          <span className="dp-l"><span>{what}</span><small>{sub}</small></span>
          <svg className="chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 6.5 L5 3.5 L8 6.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      </section>
    );
  }

  return (
    <section className="glass dist map-only" id="dist">
      <button className="lg-head" aria-expanded onClick={() => setState({ distOpen: false })}>
        <span><b className="big">{fmt((100 * iso) / total)} %</b> {what} <span className="muted">({fmt(iso)} hab.)</span></span>
        <span className="chev">▾</span>
      </button>
      <div className="stack">
        {rows.map((r) => <i key={r.id} style={{ width: `${(100 * r.pop) / total}%`, background: r.color }} title={`${r.label} : ${fmt(r.n)} douars · ${fmt(r.pop)} hab.`} />)}
      </div>
      <div className="dist-list">
        {rows.map((r) => (
          <span key={r.id} title={`${fmt(r.n)} douars · ${fmt(r.pop)} hab.`}><i style={{ background: r.color }} />{r.label} <b>{fmt((100 * r.pop) / total)} %</b></span>
        ))}
      </div>
      <div className="note">
        {winter ? <>Niveaux selon l&apos;indice EARI, calculé pour l&apos;hiver</> : <>Temps jusqu&apos;au centre de santé le plus proche {SEASON_TXT[season]} (moteur d&apos;accès de l&apos;équipe)</>}
        {conf.length < 2 ? ` · confiance ${conf.map((c) => CONFIG.confidenceLabels[c].toLowerCase()).join(", ")}` : ""}
      </div>
    </section>
  );
}
