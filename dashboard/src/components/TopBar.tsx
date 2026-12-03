"use client";
import type { Season } from "@/lib/config";
import { fmt, SEASON_NAME } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import SearchBox from "./SearchBox";

const SEASONS: Array<[Season, string, string?]> = [
  ["summer", "☀ Été"],
  ["winter", "❄ Hiver"],
  ["severe", "❄❄ Neige forte", "Hiver sévère : forte neige (moteur d'accès, étape 05)"],
];

export default function TopBar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const located = data.villages.length;
  const total = data.provinces.reduce((s, p) => s + p.douars, 0) || data.byCode.size;
  const unlocated = data.provinces.reduce((s, p) => s + p.unlocated, 0);

  return (
    <header className="top map-only">
      <div className="pill loc" title={`${fmt(unlocated)} douars sur ${fmt(total)} n'ont pas de coordonnées et sont exclus de la carte et des indicateurs d'accès.`}>
        📍 Région TTH <span className="muted">· {data.provinces.length} provinces · {fmt(located)} localisés</span>
      </div>
      <SearchBox />
      <div className="pill seg season" role="group" aria-label="Saison">
        {SEASONS.map(([k, label, title]) => (
          <button key={k} title={title ?? `Temps de trajet en ${SEASON_NAME[k]}`} className={season === k ? "on" : ""} onClick={() => setState({ season: k })}>{label}</button>
        ))}
      </div>
    </header>
  );
}
