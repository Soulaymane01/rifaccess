"use client";
// Douars prioritaires: a full-width table workspace (no map). The table carries
// the priority ranking and the main access indicators; a row unfolds into the
// complete douar profile, access times, school EARI and reasons.
import Link from "next/link";
import { Fragment, useEffect, useMemo, useState, type KeyboardEvent } from "react";
import { CONFIG } from "@/lib/config";
import { CONF_COLOR, fmt, norm, reasons, sum } from "@/lib/format";
import { selectDouar, setState, useUI, type UIState } from "@/lib/store";
import type { Confidence, Village } from "@/lib/types";

const COLS: Array<{ k: string; label: string; num?: boolean; sortKey?: string }> = [
  { k: "regional_eari_rank", label: "Rang TTH", num: true, sortKey: "regional_eari_rank" },
  { k: "douar_name_ar", label: "Douar" },
  { k: "commune_name_fr", label: "Commune" },
  { k: "population", label: "Hab.", num: true },
  { k: "eari", label: "EARI", num: true },
  { k: "level", label: "Niveau", sortKey: "eari" },
  { k: "time_health_winter_min", label: "Santé ❄", num: true },
  { k: "time_health_summer_min", label: "Santé ☀", num: true },
  { k: "time_primary_school_winter_min", label: "École ❄", num: true },
  { k: "school_eari", label: "EARI école", num: true },
  { k: "service_bundle", label: "Services", num: true },
  { k: "vulnerability_pct", label: "Vuln.", num: true },
  { k: "geolocation_confidence", label: "Confiance" },
];
const CONF_ORDER: Record<string, number> = { high: 0, medium: 1, unlocated: 2 };

export function listRows(villages: Village[], L: UIState["list"]): Village[] {
  const q = norm(L.q);
  const rows = villages.filter((v) =>
    (!L.province || v.province === L.province) && (!L.commune || v.commune_code === L.commune) && (!L.level || v.level.id === L.level) && L.conf.includes(v.geolocation_confidence) &&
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

function dateLabel(iso: string | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short", year: "numeric" });
}

/** 127 -> 2 h 07, 45 -> 45 min. */
function fmtTime(min: number | null): string {
  if (min == null) return "–";
  const t = Math.round(min);
  if (t < 60) return `${fmt(t)} min`;
  const h = Math.floor(t / 60), m = t % 60;
  return m ? `${h} h ${String(m).padStart(2, "0")}` : `${h} h`;
}

function exportCSV(rows: Village[], commune: string) {
  const cols = ["eari_rank", "eari", "eari_top20", "equity_intersection", "school_eari", "school_eari_rank", "school_eari_top20", "school_equity_intersection",
    "nearest_primary_school_name", "service_bundle", "isolation_rank", "douar_code", "douar_name_ar", "commune_name_fr", "population", "households",
    "vulnerability_pct", "share_60_plus", "abi_total", "abi_per_capita", "isolation_score_winter", "isolated_flag_winter",
    "time_health_winter_min", "time_health_summer_min", "time_health_severe_min", "time_hospital_winter_min", "time_primary_school_winter_min",
    "time_college_winter_min", "time_road_winter_min", "geolocation_confidence", "lat", "lon", "reasons_winter"];
  const cell = (x: unknown) => { const s = x == null ? "" : String(x); return /[",;\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const csv = "﻿" + [cols.join(","), ...rows.map((v) => cols.map((c) => cell(v[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = `douars_prioritaires${commune ? "_" + commune : ""}.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const SERVICES: Array<{ field: string; label: string; threshold: number }> = [
  { field: "health", label: "Centre de santé", threshold: CONFIG.method.thresholds.health_centre },
  { field: "hospital", label: "Hôpital", threshold: CONFIG.method.thresholds.hospital },
  { field: "primary_school", label: "École primaire", threshold: CONFIG.method.thresholds.primary_school },
  { field: "college", label: "Collège", threshold: CONFIG.method.thresholds.college },
  { field: "road", label: "Route (à pied)", threshold: CONFIG.method.thresholds.road },
];

function DouarDetail({ v, total, onClose }: { v: Village; total: number; onClose: () => void }) {
  const reasonsList = reasons(v.reasons_winter);
  const time = (field: string, season: "winter" | "summer" | "severe") => {
    const x = v[`time_${field}_${season}_min`];
    return x == null ? null : Number(x);
  };
  const m1 = v.m1_pred_winter_min == null ? null : `≈ ${fmt(v.m1_pred_winter_min)} min (${fmt(v.m1_p10_winter_min)}–${fmt(v.m1_q90_winter_min)})`;

  return (
    <div className="list-detail-inner">
      <div className="list-detail-head">
        <div>
          <b dir="rtl" lang="ar">{v.douar_name_ar || v.douar_code}</b>
          <span>{v.commune_name_fr} · {v.province} · code {v.douar_code}</span>
        </div>
        <div className="list-detail-actions">
          <Link href="/carte" className="list-detail-map" onClick={() => selectDouar(v.douar_code, { fly: true, pin: true })}>Ouvrir sur la carte →</Link>
          <button type="button" className="list-detail-close" aria-label="Fermer le détail" onClick={onClose}>✕</button>
        </div>
      </div>

      <div className="list-detail-grid">
        <section className="list-detail-col">
          <h4>Profil</h4>
          <div className="detail-kv"><span>Population</span><b>{fmt(v.population)} hab.</b></div>
          <div className="detail-kv"><span>Ménages</span><b>{fmt(v.households)}</b></div>
          <div className="detail-kv"><span>Part ≥ 60 ans</span><b>{fmt(v.share_60_plus, 1)} %</b></div>
          <div className="detail-kv"><span>Vulnérabilité</span><b>{v.vulnerability_pct == null ? "–" : `${fmt(100 * v.vulnerability_pct)} / 100`}</b></div>
          <div className="detail-kv"><span>Confiance</span><b style={{ color: CONF_COLOR[v.geolocation_confidence] }}>{CONFIG.confidenceLabels[v.geolocation_confidence]}</b></div>
          <div className="detail-kv"><span>Coordonnées</span><b>{v.lat == null || v.lon == null ? "–" : `${fmt(v.lat, 5)} · ${fmt(v.lon, 5)}`}</b></div>
          <div className="detail-kv"><span>Fardeau / habitant</span><b>{v.abi_per_capita == null ? "–" : `${fmt(v.abi_per_capita, 1)} h/an`}</b></div>
          {m1 && <div className="detail-kv"><span>M1 santé</span><b>{m1}</b></div>}
        </section>

        <section className="list-detail-col">
          <h4>Temps d&apos;accès</h4>
          <div className="detail-times-wrap">
            <table className="detail-times">
              <thead><tr><th>Service</th><th className="num">Hiver</th><th className="num">Été</th><th className="num">Neige</th></tr></thead>
              <tbody>
                {SERVICES.map((s) => {
                  const w = time(s.field, "winter"), su = time(s.field, "summer"), se = time(s.field, "severe");
                  const cls = (x: number | null) => x != null && x > s.threshold ? " over" : "";
                  return (
                    <tr key={s.field}>
                      <td>{s.label} <small>&gt; {s.threshold} min</small></td>
                      <td className={`num${cls(w)}`}>{fmtTime(w)}</td>
                      <td className={`num${cls(su)}`}>{fmtTime(su)}</td>
                      <td className={`num${cls(se)}`}>{fmtTime(se)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="detail-note">Rouge = au-delà du seuil du service. La neige forte n&apos;est pas calculée pour tous les douars.</p>
        </section>

        <section className="list-detail-col">
          <h4>Priorité</h4>
          <div className="detail-kv"><span>EARI santé</span><b style={{ color: v.level.color }}>{fmt(v.eari ?? v.isolation_score_winter)} / 100 · rang TTH {fmt(v.regional_eari_rank ?? v.eari_rank ?? v.isolation_rank)} / {fmt(total)}</b></div>
          <div className="detail-kv"><span>Rang provincial</span><b>{fmt(v.eari_rank ?? v.isolation_rank)}</b></div>
          <div className="detail-kv"><span>Top 20 % EARI</span><b>{v.eari_top20 === 1 ? "Oui" : "Non"}</b></div>
          <div className="detail-kv"><span>EARI école</span><b>{fmt(v.school_eari)} / 100{v.regional_school_eari_rank != null ? ` · rang TTH ${fmt(v.regional_school_eari_rank)}` : v.school_eari_rank != null ? ` · rang ${fmt(v.school_eari_rank)}` : ""}</b></div>
          <div className="detail-kv"><span>Top 20 % école</span><b>{v.school_eari_top20 === 1 ? "Oui" : "Non"}</b></div>
          <div className="detail-kv"><span>Services à portée</span><b>{v.service_bundle == null ? "–" : `${fmt(v.service_bundle)} / 5`}</b></div>
          <div className="detail-kv"><span>Double désavantage</span><b className={v.equity_intersection === 1 ? "dd" : ""}>{v.equity_intersection === 1 ? "◆ Oui" : "Non"}</b></div>
          <div className="detail-kv"><span>Double désavantage école</span><b className={v.school_equity_intersection === 1 ? "dd" : ""}>{v.school_equity_intersection === 1 ? "◆ Oui" : "Non"}</b></div>
          <div className="detail-kv"><span>École la plus proche</span><b>{v.nearest_primary_school_name || "–"}</b></div>
          <div className="detail-reasons">
            <span>Motifs d&apos;isolement</span>
            {reasonsList.length ? <ul>{reasonsList.slice(0, 5).map((r) => <li key={r}>{r}</li>)}</ul> : <p>Aucun motif détaillé.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}

export default function ListView() {
  const data = useUI((s) => s.data)!;
  const L = useUI((s) => s.list);
  const [q, setQ] = useState(L.q);
  const [expanded, setExpanded] = useState<string | null>(null);
  const setList = (p: Partial<UIState["list"]>) => setState((s) => ({ list: { ...s.list, ...p } }));

  // Debounce the text filter.
  useEffect(() => { const t = setTimeout(() => setList({ q }), 200); return () => clearTimeout(t); }, [q]);

  const rows = useMemo(() => listRows(data.villages, L), [data, L]);
  const pop = sum(rows.map((v) => v.population));
  const allPop = sum(data.villages.map((v) => v.population));
  const isoRows = rows.filter((v) => v.level.id === "very" || v.level.id === "iso");
  const ddRows = rows.filter((v) => v.equity_intersection === 1);
  const overRows = rows.filter((v) => Number(v.time_health_winter_min) > CONFIG.thresholdMin);
  const schoolRows = rows.filter((v) => Number(v.time_primary_school_winter_min) > CONFIG.scenarios.school.defaults.threshold);
  const communes = useMemo(() => [...data.communes].sort((a, b) => a.commune_name_fr.localeCompare(b.commune_name_fr, "fr")), [data]);
  const communeOptions = useMemo(() => communes.filter((c) => !L.province || c.province === L.province), [communes, L.province]);
  const h = (data.manifest.headline ?? {}) as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const unlocated = Number(h.r1_douars_unlocated ?? data.provinces.reduce((s, p) => s + p.unlocated, 0));
  const totalDouars = Number(h.r1_douars_total ?? data.villages.length + unlocated);
  const source = data.source === "api" ? "API PostGIS" : "Fichiers handoff";
  const generated = dateLabel(data.manifest.generated_at);

  // Close a detail row if its douar disappears with the filters.
  useEffect(() => {
    if (expanded && !rows.some((v) => v.douar_code === expanded)) setExpanded(null);
  }, [rows, expanded]);

  const toggleConf = (c: Confidence) => {
    if (L.conf.includes(c) && L.conf.length === 1) return;
    setList({ conf: L.conf.includes(c) ? L.conf.filter((x) => x !== c) : [...L.conf, c] });
  };
  const firstDir = (k: string): 1 | -1 => (["regional_eari_rank", "eari_rank", "douar_name_ar", "commune_name_fr", "service_bundle", "geolocation_confidence"].includes(k) ? 1 : -1);
  const sortBy = (k: string) => setList({ dir: L.sort === k ? (-L.dir as 1 | -1) : firstDir(k), sort: k });
  const reset = () => {
    setQ("");
    setList({ province: "", commune: "", level: "", q: "", conf: ["high", "medium"], equity: false, sort: "regional_eari_rank", dir: 1 });
  };
  const openRow = (code: string) => setExpanded((x) => (x === code ? null : code));
  const onRowKey = (e: KeyboardEvent<HTMLTableRowElement>, code: string) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openRow(code); }
  };

  return (
    <div className="dash-page list-page">
      <main className="dash-wrap list-wrap">
        <header className="dash-head">
          <div>
            <div className="dash-kicker">RifAccess · Région TTH</div>
            <h1>Douars prioritaires</h1>
            <p>Classement des douars localisés des 8 provinces par indice EARI, avec accès aux soins, à l&apos;école, aux services et qualité de position.</p>
          </div>
          <div className="dash-head-side">
            <div className="dash-meta">
              <span className={`src-badge ${data.source}`}>{source}</span>
              <span>Contrat v{data.manifest.schema_version}</span>
              {generated && <span>Données du {generated}</span>}
              <span>{fmt(data.villages.length)} localisés · {fmt(unlocated)} sans coordonnées</span>
            </div>
            <div className="dash-actions">
              <button type="button" className="dash-btn" onClick={() => exportCSV(rows, L.commune)}>⬇ Exporter CSV</button>
              <Link href="/carte" className="dash-btn ghost">Carte d&apos;enclavement →</Link>
            </div>
          </div>
        </header>

        <section className="dash-kpis" aria-label="Indicateurs de la sélection">
          <article className="dash-kpi">
            <span className="dash-kpi-l">Douars affichés</span>
            <b>{fmt(rows.length)}</b>
            <small>sur {fmt(data.villages.length)} localisés · {fmt(unlocated)} sans coordonnées exclus</small>
          </article>
          <article className="dash-kpi">
            <span className="dash-kpi-l">Population affichée</span>
            <b>{fmt(pop)}</b>
            <small>sur {fmt(allPop)} habitants localisés</small>
          </article>
          <article className="dash-kpi hot">
            <span className="dash-kpi-l">Isolés / très isolés</span>
            <b>{fmt(isoRows.length)} <em>douars</em></b>
            <small>{fmt(sum(isoRows.map((v) => v.population)))} hab. · top 20 % EARI</small>
          </article>
          <article className="dash-kpi hot">
            <span className="dash-kpi-l">Plus de {CONFIG.thresholdMin} min · santé</span>
            <b>{fmt(overRows.length)} <em>douars</em></b>
            <small>{fmt(sum(overRows.map((v) => v.population)))} hab. · hiver</small>
          </article>
          <article className="dash-kpi hot">
            <span className="dash-kpi-l">Double désavantage</span>
            <b>{fmt(ddRows.length)} <em>douars</em></b>
            <small>{fmt(sum(ddRows.map((v) => v.population)))} hab. · santé</small>
          </article>
          <article className="dash-kpi warn">
            <span className="dash-kpi-l">École à plus de {CONFIG.scenarios.school.defaults.threshold} min</span>
            <b>{fmt(schoolRows.length)} <em>douars</em></b>
            <small>{fmt(sum(schoolRows.map((v) => v.population)))} hab. · hiver</small>
          </article>
        </section>

        <section className="dash-card list-table-card">
          <div className="list-card-head">
            <div className="list-filters">
              <label className="list-search">
                <span aria-hidden="true">🔍</span>
                <input type="search" placeholder="Nom, code ou commune…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher un douar" />
              </label>
              <select value={L.province} onChange={(e) => setList({ province: e.target.value, commune: "" })} aria-label="Filtrer par province">
                <option value="">Toutes les provinces</option>
                {data.provinces.map((p) => <option key={p.province} value={p.province}>{p.province}</option>)}
              </select>
              <select value={L.commune} onChange={(e) => setList({ commune: e.target.value })} aria-label="Filtrer par commune">
                <option value="">Toutes les communes</option>
                {communeOptions.map((c) => <option key={c.commune_code} value={c.commune_code}>{c.commune_name_fr}</option>)}
              </select>
              <select value={L.level} onChange={(e) => setList({ level: e.target.value })} aria-label="Filtrer par niveau">
                <option value="">Tous les niveaux</option>
                {CONFIG.levels.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
              </select>
              <div className="list-chips" role="group" aria-label="Confiance de géolocalisation">
                {(["high", "medium"] as Confidence[]).map((c) => (
                  <button type="button" key={c} className={L.conf.includes(c) ? "on" : ""} onClick={() => toggleConf(c)}>{CONFIG.confidenceLabels[c]}</button>
                ))}
              </div>
              <button type="button" className={`list-equity${L.equity ? " on" : ""}`} aria-pressed={L.equity} onClick={() => setList({ equity: !L.equity })}
                title="Douars à la fois très vulnérables et très isolés (EARI) — groupe d'équité de l'équipe">◆ Double désavantage</button>
              <button type="button" className="list-reset" onClick={reset}>Réinitialiser</button>
            </div>
            <div className="list-summary">
              <span><b>{fmt(rows.length)}</b> douars</span>
              <span><b>{fmt(pop)}</b> habitants</span>
              <span><b>{fmt(isoRows.length)}</b> isolés ou très isolés</span>
              <span className="muted">{fmt(totalDouars)} douars au contrat · {fmt(unlocated)} sans coordonnées non classables</span>
            </div>
          </div>

          <div className="list-table-scroll">
            <table className="list-table">
              <thead>
                <tr>
                  {COLS.map((c) => (
                    <th key={c.k} className={`${c.num ? "num" : ""}${L.sort === (c.sortKey ?? c.k) ? " sorted" : ""}`}
                      onClick={() => sortBy(c.sortKey ?? c.k)}>
                      {c.label}{L.sort === (c.sortKey ?? c.k) ? (L.dir === 1 ? " ▲" : " ▼") : ""}
                    </th>
                  ))}
                  <th className="list-chev-head"><span aria-hidden="true">+</span><span className="sr-only">Détails</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 && <tr><td colSpan={COLS.length + 1} className="list-empty">Aucun douar ne correspond aux filtres.</td></tr>}
                {rows.map((v) => {
                  const open = expanded === v.douar_code;
                  const overHealth = Number(v.time_health_winter_min) > CONFIG.thresholdMin;
                  const overSummer = Number(v.time_health_summer_min) > CONFIG.thresholdMin;
                  const overSchool = Number(v.time_primary_school_winter_min) > CONFIG.scenarios.school.defaults.threshold;
                  return (
                    <Fragment key={v.douar_code}>
                      <tr className={`list-row${open ? " open" : ""}`} tabIndex={0} aria-expanded={open} data-code={v.douar_code}
                        onClick={() => openRow(v.douar_code)} onKeyDown={(e) => onRowKey(e, v.douar_code)}>
                        <td className="num">{fmt(v.regional_eari_rank ?? v.eari_rank ?? v.isolation_rank)}</td>
                        <td dir="rtl" lang="ar" className="ar">
                          {v.equity_intersection === 1 && <span className="dd-mark" title="Double désavantage santé">◆ </span>}
                          {v.douar_name_ar || v.douar_code}
                        </td>
                        <td><b>{v.commune_name_fr}</b><small>{v.province}</small></td>
                        <td className="num">{fmt(v.population)}</td>
                        <td className="num"><span className="lv" style={{ background: v.level.color }}>{fmt(v.eari ?? v.isolation_score_winter)}</span></td>
                        <td><span className="list-level"><i style={{ background: v.level.color }} />{v.level.label}</span></td>
                        <td className={`num${overHealth ? " over" : ""}`}>{fmt(v.time_health_winter_min)}</td>
                        <td className={`num${overSummer ? " over" : ""}`}>{fmt(v.time_health_summer_min)}</td>
                        <td className={`num${overSchool ? " over" : ""}`}>{fmt(v.time_primary_school_winter_min)}</td>
                        <td className="num">{fmt(v.school_eari)}</td>
                        <td className="num">{v.service_bundle == null ? "–" : `${fmt(v.service_bundle)}/5`}</td>
                        <td className="num">{v.vulnerability_pct == null ? "–" : fmt(100 * v.vulnerability_pct)}</td>
                        <td><span className="list-conf"><i style={{ background: CONF_COLOR[v.geolocation_confidence] }} />{CONFIG.confidenceLabels[v.geolocation_confidence]}</span></td>
                        <td className="list-chev" aria-hidden="true">{open ? "▾" : "▸"}</td>
                      </tr>
                      {open && (
                        <tr className="list-detail-row">
                          <td colSpan={COLS.length + 1}><DouarDetail v={v} total={data.villages.length} onClose={() => setExpanded(null)} /></td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="list-foot">
            <span>Rang TTH et EARI = priorité régionale de l&apos;équipe (hiver). Services = services essentiels dans leur seuil. Vuln. = indice de vulnérabilité /100. ◆ = double désavantage. Rouge = au-delà du seuil.</span>
            <span>Cliquez sur une ligne pour ouvrir le détail complet.</span>
          </div>
        </section>
      </main>
    </div>
  );
}
