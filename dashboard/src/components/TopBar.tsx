"use client";
import { CONFIG, type IndicatorKey, type Season } from "@/lib/config";
import { fmt } from "@/lib/format";
import { setScope, setState, useUI } from "@/lib/store";
import type { Confidence } from "@/lib/types";
import SearchBox from "./SearchBox";

const SEASONS: Array<[Season, string, string?]> = [
  ["summer", "☀ Été"],
  ["winter", "❄ Hiver"],
  ["severe", "❄❄ Neige forte", "Hiver sévère : forte neige (moteur d'accès, étape 05)"],
];
const CONFS: Array<[Confidence, string]> = [["high", "Haute"], ["medium", "Moyenne"], ["low", "Faible"]];

export default function TopBar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const scope = useUI((s) => s.scope);

  const toggleConf = (c: Confidence) => {
    if (conf.includes(c) && conf.length === 1) return; // keep at least one
    setState({ conf: conf.includes(c) ? conf.filter((x) => x !== c) : [...conf, c] });
  };

  return (
    <header className="top map-only">
      <div className="pill">📍 Chefchaouen <span className="muted">(pilote · {fmt(data.villages.length)} douars)</span></div>
      {data.region.length > 0 && (
        <div className="pill seg" role="group" aria-label="Périmètre">
          <span className="lbl">Périmètre</span>
          <button className={scope === "pilot" ? "on" : ""} onClick={() => setScope("pilot")}>Pilote</button>
          <button className={scope === "region" ? "on" : ""} onClick={() => setScope("region")}>Région TTH ({fmt(data.villages.length + data.region.length)})</button>
        </div>
      )}
      <SearchBox />
      <div className="pill seg" role="group" aria-label="Saison">
        {SEASONS.map(([k, label, title]) => (
          <button key={k} title={title} className={season === k ? "on" : ""} onClick={() => setState({ season: k })}>{label}</button>
        ))}
      </div>
      <label className="pill">
        <select id="indicator" aria-label="Indicateur" value={indicator} onChange={(e) => setState({ indicator: e.target.value as IndicatorKey })}>
          {Object.entries(CONFIG.indicators).map(([k, v]) => <option key={k} value={k}>Indicateur : {v.label}</option>)}
        </select>
      </label>
      <div className="pill chips" role="group" aria-label="Confiance de géolocalisation">
        <span className="lbl">Confiance</span>
        {CONFS.map(([k, label]) => (
          <button key={k} className={conf.includes(k) ? "on" : ""} onClick={() => toggleConf(k)}>{label}</button>
        ))}
      </div>
    </header>
  );
}
