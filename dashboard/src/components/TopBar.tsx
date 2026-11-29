"use client";
import type { Season } from "@/lib/config";
import { fmt, SEASON_NAME } from "@/lib/format";
import { setScope, setState, useUI } from "@/lib/store";
import SearchBox from "./SearchBox";

const SEASONS: Array<[Season, string, string?]> = [
  ["summer", "☀ Été"],
  ["winter", "❄ Hiver"],
  ["severe", "❄❄ Neige forte", "Hiver sévère : forte neige (moteur d'accès, étape 05)"],
];

export default function TopBar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const scope = useUI((s) => s.scope);
  const unlocated = [...data.byCode.values()].filter((v) => v.geolocation_confidence === "unlocated" && v.province === "Chefchaouen").length;

  return (
    <header className="top map-only">
      <div className="pill loc" title={`${fmt(unlocated)} douars du pilote n'ont pas de coordonnées et sont exclus de la carte et des indicateurs d'accès.`}>
        📍 Chefchaouen <span className="muted">· pilote · {fmt(data.villages.length)} localisés</span>
      </div>
      {data.region.length > 0 && (
        <div className="pill seg scope" role="group" aria-label="Périmètre">
          <span className="lbl">Périmètre</span>
          <button className={scope === "pilot" ? "on" : ""} onClick={() => setScope("pilot")}>Pilote</button>
          <button className={scope === "region" ? "on" : ""} onClick={() => setScope("region")} title={`${fmt(data.villages.length + data.region.length)} douars (pilote + région TTH)`}>Région TTH</button>
        </div>
      )}
      <SearchBox />
      <div className="pill seg season" role="group" aria-label="Saison">
        {SEASONS.map(([k, label, title]) => (
          <button key={k} title={title ?? `Temps de trajet en ${SEASON_NAME[k]}`} className={season === k ? "on" : ""} onClick={() => setState({ season: k })}>{label}</button>
        ))}
      </div>
    </header>
  );
}
