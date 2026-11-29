"use client";
import { CONFIG, type IndicatorKey, type Season } from "@/lib/config";
import { fmt, SEASON_NAME } from "@/lib/format";
import { setScope, setState, useUI } from "@/lib/store";
import type { Confidence } from "@/lib/types";
import SearchBox from "./SearchBox";

const SEASONS: Array<[Season, string, string?]> = [
  ["summer", "☀ Été"],
  ["winter", "❄ Hiver"],
  ["severe", "❄❄ Neige forte", "Hiver sévère : forte neige (moteur d'accès, étape 05)"],
];
const CONFS: Array<[Confidence, string]> = [["high", "Haute"], ["medium", "Moyenne"]];
// Map colouring, in two groups. The old isolation score is no longer offered here: it stays a reference in « Méthode ».
const IND_GROUPS: Array<{ label: string; items: Array<[IndicatorKey, string, string]> }> = [
  { label: "Priorité", items: [
    ["eari", "EARI santé", "Indice EARI (hiver) : accès aux 5 services, effet de la saison, capacité des centres, amplifié par la vulnérabilité"],
    ["school_eari", "EARI école", "Indice EARI école (hiver) : accès à l'école primaire officielle la plus proche, amplifié par la part d'enfants"],
  ] },
  { label: "Temps de trajet", items: [
    ["health", "Santé", "Temps jusqu'au centre de santé le plus proche"],
    ["hospital", "Hôpital", "Temps jusqu'à l'hôpital le plus proche"],
    ["school", "École", "Temps jusqu'à l'école primaire officielle la plus proche"],
    ["road", "Route", "Marche jusqu'à la route goudronnée la plus proche"],
  ] },
];

export default function TopBar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const scope = useUI((s) => s.scope);
  const unlocated = [...data.byCode.values()].filter((v) => v.geolocation_confidence === "unlocated" && v.province === "Chefchaouen").length;

  const toggleConf = (c: Confidence) => {
    if (conf.includes(c) && conf.length === 1) return; // keep at least one
    setState({ conf: conf.includes(c) ? conf.filter((x) => x !== c) : [...conf, c] });
  };

  return (
    <header className="top map-only">
      <div className="pill" title={`${fmt(unlocated)} douars du pilote n'ont pas de coordonnées et sont exclus de la carte et des indicateurs d'accès.`}>📍 Chefchaouen <span className="muted">(pilote · {fmt(data.villages.length)} localisés{unlocated ? ` / ${fmt(unlocated)} sans coord.` : ""})</span></div>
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
      <div className="pill seg ind" role="group" aria-label="Couleur des douars sur la carte">
        {IND_GROUPS.map((g, gi) => (
          <span key={g.label} className="ind-g">
            {gi > 0 && <i className="ind-sep" />}
            <span className="lbl">{g.label}</span>
            {g.items.map(([k, label, title]) => (
              <button key={k} className={indicator === k ? "on" : ""} aria-pressed={indicator === k} title={title} onClick={() => setState({ indicator: k })}>{label}</button>
            ))}
          </span>
        ))}
      </div>
      {CONFIG.indicators[indicator].winterOnly && season !== "winter" && (
        <button className="pill ind-hint" onClick={() => setState({ indicator: indicator === "school_eari" ? "school" : "health" })}
          title="L'indice EARI est calculé pour l'hiver : les couleurs des douars ne changent pas avec la saison. Les temps de trajet, eux, existent pour chaque saison.">
          ❄ {CONFIG.indicators[indicator].label.split(" (")[0]} = hiver · <u>voir le temps {indicator === "school_eari" ? "à l'école" : "au centre de santé"} en {SEASON_NAME[season]}</u>
        </button>
      )}
      <div className="pill chips" role="group" aria-label="Confiance de géolocalisation">
        <span className="lbl">Confiance</span>
        {CONFS.map(([k, label]) => (
          <button key={k} className={conf.includes(k) ? "on" : ""} onClick={() => toggleConf(k)}>{label}</button>
        ))}
      </div>
    </header>
  );
}
