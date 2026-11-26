"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { CONFIG } from "@/lib/config";
import { CONF_COLOR, fmt, norm, sum } from "@/lib/format";
import { flyToCommuneList, selectDouar, setState, useUI, type UIState } from "@/lib/store";
import type { Confidence, Village } from "@/lib/types";

const COLS = [
  { k: "eari_rank", label: "Rang", num: true },
  { k: "douar_name_ar", label: "Douar" },
  { k: "commune_name_fr", label: "Commune" },
  { k: "population", label: "Hab.", num: true },
  { k: "eari", label: "EARI", num: true },
  { k: "service_bundle", label: "Services", num: true },
  { k: "time_health_winter_min", label: "Santé ❄", num: true },
  { k: "time_road_winter_min", label: "Route ❄", num: true },
  { k: "geolocation_confidence", label: "Conf." },
];
const CONF_ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 };

export function listRows(villages: Village[], L: UIState["list"]): Village[] {
  const q = norm(L.q);
  const rows = villages.filter((v) =>
    (!L.commune || v.commune_code === L.commune) && (!L.level || v.level.id === L.level) && L.conf.includes(v.geolocation_confidence) &&
    (!L.equity || v.equity_intersection === 1) &&
    (!q || norm(v.douar_name_ar).includes(q) || v.douar_code.includes(q) || norm(v.commune_name_fr).includes(q)));
  const k = L.sort, d = L.dir;
  return rows.sort((x, y) => {
    let a = x[k] as string | number | null, b = y[k] as string | number | null;
    if (k === "geolocation_confidence") { a = CONF_ORDER[a as string]; b = CONF_ORDER[b as string]; }
    if (a == null) return 1;
    if (b == null) return -1;
    return (typeof a === "string" ? a.localeCompare(String(b), "fr") : a - (b as number)) * d;
  });
}

function exportCSV(rows: Village[], commune: string) {
  const cols = ["eari_rank", "eari", "eari_top20", "equity_intersection", "school_eari", "school_eari_rank", "school_eari_top20", "school_equity_intersection", "nearest_primary_school_name", "service_bundle", "isolation_rank", "douar_code", "douar_name_ar", "commune_name_fr", "population", "isolation_score_winter", "isolated_flag_winter",
    "time_health_winter_min", "time_health_summer_min", "time_hospital_winter_min", "time_primary_school_winter_min", "time_road_winter_min", "geolocation_confidence", "lat", "lon"];
  const cell = (x: unknown) => { const s = x == null ? "" : String(x); return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const csv = "﻿" + [cols.join(","), ...rows.map((v) => cols.map((c) => cell(v[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = `douars_prioritaires${commune ? "_" + commune : ""}.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function ListView() {
  const data = useUI((s) => s.data)!;
  const L = useUI((s) => s.list);
  const selected = useUI((s) => s.selected);
  const [q, setQ] = useState(L.q);
  const panel = useRef<HTMLElement>(null);
  const setList = (p: Partial<UIState["list"]>) => setState((s) => ({ list: { ...s.list, ...p } }));

  // Debounce the text filter.
  useEffect(() => { const t = setTimeout(() => setList({ q }), 200); return () => clearTimeout(t); }, [q]);

  // Zoom to the chosen commune, leaving room for the table.
  useEffect(() => {
    if (L.commune) flyToCommuneList(L.commune, (panel.current?.getBoundingClientRect().right ?? 780) + 40);
  }, [L.commune]);

  // Keep the selected row visible.
  useEffect(() => {
    if (selected) panel.current?.querySelector(`tr[data-code="${selected}"]`)?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const rows = useMemo(() => listRows(data.villages, L), [data, L]);
  const pop = sum(rows.map((v) => v.population));
  const iso = rows.filter((v) => v.level.id === "very" || v.level.id === "iso");
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);

  const toggleConf = (c: Confidence) => {
    if (L.conf.includes(c) && L.conf.length === 1) return;
    setList({ conf: L.conf.includes(c) ? L.conf.filter((x) => x !== c) : [...L.conf, c] });
  };
  // First click: names and rank A→Z / 1→n; numbers largest first (most isolated, most people…). Services: fewest first.
  const firstDir = (k: string): 1 | -1 => (["eari_rank", "douar_name_ar", "commune_name_fr", "service_bundle", "geolocation_confidence"].includes(k) ? 1 : -1);
  const sortBy = (k: string) => setList({ dir: L.sort === k ? (-L.dir as 1 | -1) : firstDir(k), sort: k });

  return (
    <section className="glass list-panel list-only" id="list" ref={panel}>
      <div className="lh"><h3>Douars prioritaires</h3><button className="ghost" onClick={() => exportCSV(rows, L.commune)}>⬇ Exporter CSV</button></div>
      <div className="lf">
        <input type="search" placeholder="Nom, code ou commune…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={L.commune} onChange={(e) => setList({ commune: e.target.value })}>
          <option value="">Toutes les communes</option>
          {communes.map((c) => <option key={c.commune_code} value={c.commune_code}>{c.commune_name_fr}</option>)}
        </select>
        <select value={L.level} onChange={(e) => setList({ level: e.target.value })}>
          <option value="">Tous les niveaux</option>
          {CONFIG.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
        </select>
        <button className={`dd-chip${L.equity ? " on" : ""}`} aria-pressed={L.equity} onClick={() => setList({ equity: !L.equity })}
          title="Douars à la fois très vulnérables et très isolés (EARI) — groupe d'équité de l'équipe">◆ Double désavantage</button>
        <span className="chips">
          {(["high", "medium", "low"] as Confidence[]).map((c) => (
            <button key={c} className={L.conf.includes(c) ? "on" : ""} onClick={() => toggleConf(c)}>{CONFIG.confidenceLabels[c]}</button>
          ))}
        </span>
      </div>
      <div className="ls">
        <b>{fmt(rows.length)}</b> douars · {fmt(pop)} hab. · <b style={{ color: "var(--red)" }}>{fmt(iso.length)}</b> isolés ou très isolés (top 20 % EARI, hiver · {fmt(sum(iso.map((v) => v.population)))} hab.)
      </div>
      <div className="tw">
        <table>
          <thead>
            <tr>
              {COLS.map((c) => (
                <th key={c.k} className={`${c.num ? "num" : ""}${L.sort === c.k ? " sorted" : ""}`} onClick={() => sortBy(c.k)}>
                  {c.label}{L.sort === c.k ? (L.dir === 1 ? " ▲" : " ▼") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={9} className="empty">Aucun douar ne correspond aux filtres.</td></tr>}
            {rows.map((v) => (
              <tr key={v.douar_code} data-code={v.douar_code} className={`${v.douar_code === selected ? "sel" : ""}${v.geolocation_confidence === "low" ? " low" : ""}`}
                onClick={() => selectDouar(v.douar_code, { fly: true, pin: true })}>
                <td className="num">{fmt(v.eari_rank ?? v.isolation_rank)}</td>
                <td dir="rtl" lang="ar" className="ar">{v.equity_intersection === 1 && <span className="dd-mark" title="Double désavantage">◆ </span>}{v.douar_name_ar}</td>
                <td>{v.commune_name_fr}</td>
                <td className="num">{fmt(v.population)}</td>
                <td className="num" title="Indice EARI (hiver), 0 = accessible, 100 = très isolé"><span className="lv" style={{ background: v.level.color }}>{fmt(v.eari ?? v.isolation_score_winter)}</span></td>
                <td className="num">{v.service_bundle == null ? "–" : `${fmt(v.service_bundle)}/5`}</td>
                <td className={`num${(v.time_health_winter_min as number) > CONFIG.thresholdMin ? " over" : ""}`}>{fmt(v.time_health_winter_min)}</td>
                <td className="num">{fmt(v.time_road_winter_min)}</td>
                <td><i className="cdot" style={{ background: CONF_COLOR[v.geolocation_confidence] }} title={CONFIG.confidenceLabels[v.geolocation_confidence]} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="lnote">Rang et indice EARI (priorité de l'équipe) · services = services essentiels dans leur seuil · ◆ = double désavantage · temps en hiver · rouge = au-delà de {CONFIG.thresholdMin} min · point = confiance de géolocalisation (vert haute, orange moyenne, rouge faible) · lignes pâles = position peu fiable.</div>
    </section>
  );
}
