"use client";
import { CONFIG } from "@/lib/config";
import { fmt, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";

/** "Qui est enclavé ?" — population share per isolation level, for the visible confidence classes. */
export default function DistPanel() {
  const data = useUI((s) => s.data)!;
  const conf = useUI((s) => s.conf);
  const open = useUI((s) => s.distOpen);
  const vis = data.villages.filter((v) => conf.includes(v.geolocation_confidence));
  const total = sum(vis.map((v) => v.population)) || 1;
  const rows = CONFIG.levels.map((l) => {
    const vs = vis.filter((v) => v.level.id === l.id);
    return { ...l, pop: sum(vs.map((v) => v.population)), n: vs.length };
  });
  const iso = rows[0].pop + rows[1].pop;

  if (!open) {
    return (
      <section className="glass dist map-only mini" id="dist">
        <button className="mini-btn" aria-expanded={false} onClick={() => setState({ distOpen: true })}
          title="Part de la population dans les douars isolés ou très isolés (top 20 % de l'indice EARI, calculé pour l'hiver). Ne change pas avec la saison.">
          <b className="big">{fmt((100 * iso) / total)} %</b> isolés ❄<span className="chev">▴</span>
        </button>
      </section>
    );
  }

  return (
    <section className="glass dist map-only" id="dist">
      <button className="lg-head" aria-expanded onClick={() => setState({ distOpen: false })}>
        <span><b className="big">{fmt((100 * iso) / total)} %</b> de la population isolée <span className="muted">({fmt(iso)} hab.)</span></span>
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
      <div className="note">Niveaux selon l&apos;indice EARI, calculé pour l&apos;hiver (ne change pas avec la saison){conf.length < 3 ? ` · confiance ${conf.map((c) => CONFIG.confidenceLabels[c].toLowerCase()).join(", ")}` : ""}</div>
    </section>
  );
}
