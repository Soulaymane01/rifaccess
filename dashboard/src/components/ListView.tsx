"use client";
import { useEffect, useMemo, useState } from "react";
import { CONFIG } from "@/lib/config";
import { CONF_COLOR, fmt, norm, sum } from "@/lib/format";
import { openOnMap, setState, useUI, type UIState } from "@/lib/store";
import type { Confidence, Village } from "@/lib/types";

// « Douars prioritaires »: full-page ranking (no map behind, no card). A row opens the douar on the map.
const COLS = [
  { k: "eari_rank", label: "Rang", num: true, cls: "c-rank" },
  { k: "douar_name_ar", label: "Douar", cls: "c-douar" },
  { k: "commune_name_fr", label: "Commune", cls: "c-commune" },
  { k: "population", label: "Habitants", num: true, cls: "c-pop" },
  { k: "eari", label: "EARI santé", num: true, cls: "c-eari", title: "Indice de priorité de l'équipe (hiver) : 0 = accessible, 100 = très isolé" },
  { k: "school_eari", label: "EARI école", num: true, cls: "c-seari", title: "Indice EARI école (hiver, écoles officielles)" },
  { k: "service_bundle", label: "Services", num: true, cls: "c-serv", title: "Services essentiels atteints dans leur seuil (sur 5)" },
  { k: "time_health_winter_min", label: "Centre de santé", num: true, cls: "c-time", title: "Temps jusqu'au centre de santé le plus proche, en hiver" },
  { k: "time_road_winter_min", label: "Route", num: true, cls: "c-road", title: "Temps de marche jusqu'à la route, en hiver" },
  { k: "geolocation_confidence", label: "Position", cls: "c-conf" },
];
const CONF_ORDER: Record<string, number> = { high: 0, medium: 1, low: 2, unlocated: 3 };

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

const hm = (m: number | null | undefined) => {
  if (m == null || !Number.isFinite(m)) return "–";
  const r = Math.round(m);
  return r < 60 ? `${r} min` : `${Math.floor(r / 60)} h ${String(r % 60).padStart(2, "0")}`;
};
const CONF_TXT: Record<string, string> = { high: "Fiable", medium: "À vérifier", low: "Peu fiable", unlocated: "Sans coordonnées" };

function levelOf(x: number | null | undefined, stops: number[]): string {
  const c = CONFIG.rampColors;
  if (x == null) return "#94a3b8";
  return x >= stops[3] ? c[3] : x >= stops[2] ? c[2] : x >= stops[1] ? c[1] : c[0];
}

function Score({ value, color, top }: { value: number | null | undefined; color: string; top?: boolean }) {
  if (value == null) return <span className="lp-na">–</span>;
  return (
    <span className="lp-score">
      <span className="lp-bar"><i style={{ width: `${Math.max(4, Math.min(100, value))}%`, background: color }} /></span>
      <b style={{ color }}>{fmt(value)}</b>{top && <span className="lp-top" title="Top 20 % des plus isolés">top 20 %</span>}
    </span>
  );
}

function Kpi({ value, label, sub, tone }: { value: string; label: string; sub?: string; tone?: "crit" | "dd" | "warn" }) {
  return (
    <div className={`lp-kpi${tone ? " " + tone : ""}`}>
      <b>{value}</b><span>{label}</span>{sub && <small>{sub}</small>}
    </div>
  );
}

export default function ListView() {
  const data = useUI((s) => s.data)!;
  const L = useUI((s) => s.list);
  const selected = useUI((s) => s.selected);
  const [q, setQ] = useState(L.q);
  const setList = (p: Partial<UIState["list"]>) => setState((s) => ({ list: { ...s.list, ...p } }));

  // Debounce the text filter; follow outside changes (e.g. the « sans coordonnées » chip resets it).
  useEffect(() => { const t = setTimeout(() => setList({ q }), 200); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setQ(L.q); }, [L.q]);

  const rows = useMemo(() => listRows(data.villages, L), [data, L]);
  const pop = sum(rows.map((v) => v.population));
  const iso = rows.filter((v) => v.level.id === "very" || v.level.id === "iso");
  const dd = rows.filter((v) => v.equity_intersection === 1);
  const far = rows.filter((v) => (v.time_health_winter_min as number) > CONFIG.thresholdMin);
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);
  const filtered = !!(L.q || L.commune || L.level || L.equity || L.conf.length < 3);

  const toggleConf = (c: Confidence) => {
    if (L.conf.includes(c) && L.conf.length === 1) return;
    setList({ conf: L.conf.includes(c) ? L.conf.filter((x) => x !== c) : [...L.conf, c] });
  };
  const reset = () => { setQ(""); setList({ q: "", commune: "", level: "", equity: false, conf: ["high", "medium", "unlocated"] }); };
  // First click: names and rank A→Z / 1→n; numbers largest first (most isolated, most people…). Services: fewest first.
  const firstDir = (k: string): 1 | -1 => (["eari_rank", "douar_name_ar", "commune_name_fr", "service_bundle", "geolocation_confidence"].includes(k) ? 1 : -1);
  const sortBy = (k: string) => setList({ dir: L.sort === k ? (-L.dir as 1 | -1) : firstDir(k), sort: k });

  return (
    <section className="lp list-only" id="list">
      <header className="lp-head">
        <div>
          <div className="lp-kicker">Chefchaouen · territoire pilote</div>
          <h1>Douars prioritaires</h1>
          <p>Classement par indice EARI, l&apos;indice de priorité de l&apos;équipe (hiver). Cliquer sur un douar pour l&apos;ouvrir sur la carte.</p>
        </div>
        <button className="lp-btn" onClick={() => exportCSV(rows, L.commune)}>
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 19h14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
          Exporter CSV
        </button>
      </header>

      <div className="lp-kpis">
        <Kpi value={fmt(rows.length)} label="douars affichés" sub={`${fmt(pop)} habitants`} />
        <Kpi tone="crit" value={fmt(iso.length)} label="isolés ou très isolés" sub={`top 20 % EARI · ${fmt(sum(iso.map((v) => v.population)))} hab.`} />
        <Kpi tone="dd" value={fmt(dd.length)} label="double désavantage" sub="vulnérables et très isolés" />
        <Kpi tone="warn" value={fmt(far.length)} label={`à plus de ${CONFIG.thresholdMin} min d'un centre de santé`} sub={`en hiver · ${fmt(sum(far.map((v) => v.population)))} hab.`} />
      </div>

      <div className="lp-filters">
        <label className="lp-search">
          <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" /><path d="m16 16 4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
          <input type="search" placeholder="Rechercher un douar, un code, une commune…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher" />
        </label>
        <select value={L.commune} onChange={(e) => setList({ commune: e.target.value })} aria-label="Commune">
          <option value="">Toutes les communes</option>
          {communes.map((c) => <option key={c.commune_code} value={c.commune_code}>{c.commune_name_fr}</option>)}
        </select>
        <select value={L.level} onChange={(e) => setList({ level: e.target.value })} aria-label="Niveau">
          <option value="">Tous les niveaux</option>
          {CONFIG.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
        </select>
        <button className={`lp-chip dd${L.equity ? " on" : ""}`} aria-pressed={L.equity} onClick={() => setList({ equity: !L.equity })}
          title="Douars à la fois très vulnérables et très isolés (EARI) — groupe d'équité de l'équipe">◆ Double désavantage</button>
        <div className="lp-seg" role="group" aria-label="Position">
          {(["high", "medium", "unlocated"] as Confidence[]).map((c) => (
            <button key={c} className={L.conf.includes(c) ? "on" : ""} aria-pressed={L.conf.includes(c)} onClick={() => toggleConf(c)}>
              <i style={{ background: CONF_COLOR[c] }} />{CONFIG.confidenceLabels[c]}
            </button>
          ))}
        </div>
        {filtered && <button className="lp-reset" onClick={reset}>Réinitialiser</button>}
      </div>

      <div className="lp-table">
        <table>
          <thead>
            <tr>
              {COLS.map((c) => (
                <th key={c.k} className={`${c.cls}${c.num ? " num" : ""}${L.sort === c.k ? " sorted" : ""}`} title={c.title}
                  aria-sort={L.sort === c.k ? (L.dir === 1 ? "ascending" : "descending") : "none"}>
                  <button onClick={() => sortBy(c.k)}>{c.label}<span className="lp-sort">{L.sort === c.k ? (L.dir === 1 ? "▲" : "▼") : "↕"}</span></button>
                </th>
              ))}
              <th className="c-go" aria-label="Ouvrir sur la carte" />
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={COLS.length + 1} className="lp-empty">Aucun douar ne correspond aux filtres. <button onClick={reset}>Réinitialiser</button></td></tr>
            )}
            {rows.map((v) => {
              const unloc = v.geolocation_confidence === "unlocated";
              const t = v.time_health_winter_min as number | null;
              return (
                <tr key={v.douar_code} className={`${v.douar_code === selected ? "sel" : ""}${unloc ? " unloc" : ""}`} tabIndex={0}
                  onClick={() => openOnMap(v.douar_code)} onKeyDown={(e) => { if (e.key === "Enter") openOnMap(v.douar_code); }}>
                  <td className="c-rank num">{v.eari_rank != null ? <span className={`lp-rank${v.eari_top20 === 1 ? " hot" : ""}`}>{fmt(v.eari_rank)}</span> : <span className="lp-na">–</span>}</td>
                  <td className="c-douar">
                    <span className="lp-name" dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</span>
                    <span className="lp-tags">
                      <span className="lp-lvl" style={{ color: v.level.color, background: `${v.level.color}1a` }}>{v.level.label}</span>
                      {v.equity_intersection === 1 && <span className="lp-dd" title="Double désavantage : vulnérable et très isolé">◆ double désavantage</span>}
                    </span>
                  </td>
                  <td className="c-commune">{v.commune_name_fr}</td>
                  <td className="c-pop num">{fmt(v.population)}</td>
                  <td className="c-eari num"><Score value={v.eari} color={levelOf(v.eari, CONFIG.indicators.eari.stops)} top={v.eari_top20 === 1} /></td>
                  <td className="c-seari num"><Score value={v.school_eari as number | null} color={levelOf(v.school_eari as number | null, CONFIG.indicators.school_eari.stops)} /></td>
                  <td className="c-serv num">
                    {v.service_bundle == null ? <span className="lp-na">–</span> : (
                      <span className="lp-pips" title={`${fmt(v.service_bundle)} services sur 5 dans leur seuil`}>
                        {[0, 1, 2, 3, 4].map((i) => <i key={i} className={i < (v.service_bundle as number) ? "on" : ""} />)}
                        <small>{fmt(v.service_bundle)}/5</small>
                      </span>
                    )}
                  </td>
                  <td className={`c-time num${t != null && t > CONFIG.thresholdMin ? " over" : ""}`}>{hm(t)}</td>
                  <td className="c-road num">{hm(v.time_road_winter_min as number | null)}</td>
                  <td className="c-conf"><span className="lp-conf"><i style={{ background: CONF_COLOR[v.geolocation_confidence] }} />{CONF_TXT[v.geolocation_confidence]}</span></td>
                  <td className="c-go"><span aria-hidden="true">›</span></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="lp-note">
        Temps en hiver · rouge = au-delà de {CONFIG.thresholdMin} min · services = services essentiels atteints dans leur seuil ·
        douars sans coordonnées : pas de temps calculé, jamais placés sur la carte (règle de l&apos;équipe).
      </p>
    </section>
  );
}
