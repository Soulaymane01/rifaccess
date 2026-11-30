"use client";
// "Qui est enclavé ?" — population share per isolation level, for the visible
// confidence classes. Rendered inside the right map dock.
import { CONFIG } from "@/lib/config";
import { fmt, sum } from "@/lib/format";
import { useUI } from "@/lib/store";

export default function DistContent() {
  const data = useUI((s) => s.data)!;
  const conf = useUI((s) => s.conf);
  const vis = data.villages.filter((v) => conf.includes(v.geolocation_confidence));
  const total = sum(vis.map((v) => v.population)) || 1;
  const rows = CONFIG.levels.map((l) => {
    const vs = vis.filter((v) => v.level.id === l.id);
    return { ...l, pop: sum(vs.map((v) => v.population)), n: vs.length };
  });
  const iso = rows[0].pop + rows[1].pop;

  return (
    <div className="dist-dock">
      <div className="dist-head">
        <b className="big">{fmt((100 * iso) / total)} %</b>
        <span>de la population isolée <span className="muted">({fmt(iso)} hab.)</span></span>
      </div>
      <div className="stack">
        {rows.map((r) => <i key={r.id} style={{ width: `${(100 * r.pop) / total}%`, background: r.color }} title={`${r.label} : ${fmt(r.n)} douars · ${fmt(r.pop)} hab.`} />)}
      </div>
      <div className="dist-list">
        {rows.map((r) => (
          <span key={r.id} title={`${fmt(r.n)} douars · ${fmt(r.pop)} hab.`}><i style={{ background: r.color }} />{r.label} <b>{fmt((100 * r.pop) / total)} %</b></span>
        ))}
      </div>
      <div className="note">Niveaux selon l&apos;indice EARI, calculé pour l&apos;hiver (ne change pas avec la saison){conf.length < 3 ? ` · confiance ${conf.map((c) => CONFIG.confidenceLabels[c].toLowerCase()).join(", ")}` : ""}</div>
    </div>
  );
}
