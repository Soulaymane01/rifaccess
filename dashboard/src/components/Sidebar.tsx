"use client";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { CONFIG, type Season } from "@/lib/config";
import { fmt, SEASON_ICON, SEASON_NAME, sum } from "@/lib/format";
import { playIntro, setState, setView, useUI, type View } from "@/lib/store";
import { Logo } from "./icons";

const SEASON_LONG: Record<Season, string> = { summer: "en été", winter: "en hiver (modéré)", severe: "par neige forte" };

const ic = (d: ReactNode) => <svg className="nav-ic" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{d}</svg>;
const NAV: Array<[View, string, ReactNode]> = [
  ["map", "Carte d'enclavement", ic(<><path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z" /><path d="M9 4v14M15 6v14" /></>)],
  ["list", "Douars prioritaires", ic(<><path d="M8 6h12M8 12h12M8 18h12" /><circle cx="4" cy="6" r="1" /><circle cx="4" cy="12" r="1" /><circle cx="4" cy="18" r="1" /></>)],
  ["scen", "Scénarios d'investissement", ic(<><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>)],
  ["brief", "Fiche décideur", ic(<><path d="M7 3h7l5 5v13H7z" /><path d="M14 3v5h5M10 13h6M10 17h6" /></>)],
  ["method", "Méthode & limites", ic(<><circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" /></>)],
];
const KEY = "rifaccess:side-collapsed";

export default function Sidebar() {
  const data = useUI((s) => s.data)!;
  const view = useUI((s) => s.view);
  // The menu folds into a narrow rail of icons (remembered on this browser); every view widens accordingly.
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => { try { setCollapsed(localStorage.getItem(KEY) === "1"); } catch { /* storage unavailable */ } }, []);
  const toggleSide = () => {
    const next = !collapsed;
    setCollapsed(next);
    try { localStorage.setItem(KEY, next ? "1" : "0"); } catch { /* storage unavailable */ }
  };
  useEffect(() => {
    document.body.classList.toggle("side-collapsed", collapsed);
    const t = window.setTimeout(() => window.dispatchEvent(new Event("resize")), 260); // map and panels follow the new width
    return () => window.clearTimeout(t);
  }, [collapsed]);
  const season = useUI((s) => s.season);
  const t = CONFIG.thresholdMin;
  const all = data.villages;
  const sev = data.severeSummary;

  // Population beyond the threshold for each season (Stage 05 summary when present, otherwise the contract times).
  const total = sev?.pop_total ?? sum(all.map((v) => v.population));
  const beyondFor = (s: Season): number | null => {
    if (sev?.pop_beyond_60?.[s] != null) return sev.pop_beyond_60[s];
    if (s === "severe") return null;
    return sum(all.filter((v) => (v[`time_health_${s}_min`] as number) > t).map((v) => v.population));
  };
  const seasons = (["summer", "winter", "severe"] as Season[]).map((s) => ({ s, n: beyondFor(s) })).filter((x) => x.n != null);
  const cur = beyondFor(season) ?? beyondFor("winter")!;
  const pct = (100 * cur) / (total || 1);

  const hi = all.filter((v) => v.geolocation_confidence === "high");
  const hiPct = (100 * sum(hi.filter((v) => (v.time_health_winter_min as number) > t).map((v) => v.population))) / (sum(hi.map((v) => v.population)) || 1);
  const note = `Habitants dont le trajet jusqu'au centre de santé le plus proche (marche puis véhicule) dépasse ${t} min, ${SEASON_LONG[season]}. `
    + `Douars à géolocalisation haute confiance seulement (hiver) : ${fmt(hiPct, 1)} %. `
    + "Validé sur données (desk), pas sur le terrain. "
    + `Sources : HCP RGPH 2024, OpenStreetMap, Copernicus DEM, WorldPop. Contrat de données v${data.manifest.schema_version} (${String(data.manifest.generated_at).slice(0, 10)}). `
    + (data.source === "api" ? `Données servies par l'API RifAccess${data.apiHealth?.version ? ` v${data.apiHealth.version}` : ""} (PostGIS).` : "Données lues dans output/handoff (API non détectée).");

  return (
    <aside className={`side glass-strong${collapsed ? " collapsed" : ""}`}>
      <div className="logo">
        <Logo />
        <div className="logo-t"><b>RIFACCESS</b><small>Indice d&apos;accès rural</small></div>
      </div>
      <button type="button" className="side-toggle" onClick={toggleSide} aria-expanded={!collapsed}
        title={collapsed ? "Déplier le menu" : "Replier le menu"} aria-label={collapsed ? "Déplier le menu" : "Replier le menu"}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d={collapsed ? "m10 6 6 6-6 6" : "m14 6-6 6 6 6"} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      <nav className="nav">
        {NAV.map(([k, label, icon]) => (
          <a key={k} href="#" className={view === k ? "on" : ""} onClick={(e) => { e.preventDefault(); setView(k); }} title={collapsed ? label : undefined}>
            {icon}<span className="nav-t">{label}</span>
          </a>
        ))}
        <a href="#" className="nav-intro" onClick={(e) => { e.preventDefault(); playIntro(); }} title={collapsed ? "Revoir l'introduction" : undefined}>
          <span aria-hidden="true">▶</span><span className="nav-t"> Revoir l&apos;introduction</span>
        </a>
      </nav>
      {/* Map diagnosis KPI: hidden on the Investment Lab, where the season toggles have no effect (winter-only scenarios). */}
      {view !== "scen" && !collapsed && (
      <div className="headline">
        <div className="kc-head"><span>Chiffre clé · <b>{SEASON_NAME[season]}</b></span><span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span></div>
        <div className="big">{fmt(cur)}</div>
        <p>habitants à plus de {t === 60 ? "1 h" : `${t} min`} d&apos;un centre de santé</p>
        <div className="kc-bar"><i style={{ width: `${Math.min(100, pct)}%` }} /></div>
        <small>{fmt(pct, 1)} % de la population rurale du pilote</small>
        <div className="kc-seasons">
          {seasons.map((x) => (
            <button key={x.s} type="button" className={x.s === season ? "on" : ""} aria-pressed={x.s === season}
              title={`Afficher ${SEASON_LONG[x.s]} : ${fmt(x.n)} habitants`} onClick={() => setState({ season: x.s })}>
              {SEASON_ICON[x.s]} {fmt((100 * x.n!) / (total || 1))} %
            </button>
          ))}
        </div>
      </div>
      )}
    </aside>
  );
}
