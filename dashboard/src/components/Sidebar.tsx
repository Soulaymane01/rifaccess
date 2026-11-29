"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CONFIG, type Season } from "@/lib/config";
import { fmt, SEASON_ICON, SEASON_NAME, sum } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import { Logo } from "./icons";

const SEASON_LONG: Record<Season, string> = { summer: "en été", winter: "en hiver (modéré)", severe: "par neige forte" };

const NAV: Array<[string, string, string]> = [
  ["/", "Carte d'enclavement", "map"],
  ["/douars", "Douars prioritaires", "list"],
  ["/scenarios", "Scénarios d'investissement", "scen"],
  ["/brief", "Fiche de synthèse", "brief"],
];

export default function Sidebar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const pathname = usePathname();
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

  const active = (href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));

  return (
    <aside className="side glass-strong">
      <div className="logo">
        <Logo />
        <div><b>RIFACCESS</b><small>Indice d&apos;accès rural</small></div>
      </div>
      <nav className="nav">
        {NAV.map(([href, label]) => (
          <Link key={href} href={href} className={active(href) ? "on" : ""}>{label}</Link>
        ))}
      </nav>
      <div className="headline">
        <div className="kc-head"><span>Chiffre clé · <b>{SEASON_NAME[season]}</b></span><span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span></div>
        <div className="big">{fmt(cur)}</div>
        <p>habitants à plus de {t === 60 ? "1 h" : `${t} min`} d&apos;un centre de santé</p>
        <div className="kc-bar"><i style={{ width: `${Math.min(100, pct)}%` }} /></div>
        <small>{fmt(pct, 1)} % de la population localisée du pilote</small>
        <div className="kc-seasons">
          {seasons.map((x) => (
            <button key={x.s} type="button" className={x.s === season ? "on" : ""} aria-pressed={x.s === season}
              title={`Afficher ${SEASON_LONG[x.s]} : ${fmt(x.n)} habitants`} onClick={() => setState({ season: x.s })}>
              {SEASON_ICON[x.s]} {fmt((100 * x.n!) / (total || 1))} %
            </button>
          ))}
        </div>
      </div>
      <Link href="/method" className={`side-help${active("/method") ? " on" : ""}`} title="Méthode, sources, limites et hypothèses">
        <span className="help-dot">?</span> Aide &amp; méthodologie
      </Link>
      <div className="foot">
        <div><b>RifAccess</b> · pilote Chefchaouen</div>
        <div>Données HCP RGPH 2024, OSM, Copernicus, WorldPop.</div>
        <div className="caveat">Validé sur données (desk), pas sur le terrain.</div>
      </div>
    </aside>
  );
}
