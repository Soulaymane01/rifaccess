"use client";
// Map display settings — indicator, confidence classes and the winter-only hint.
// Moved out of the top bar into the map dock so the map stays uncluttered.
import { CONFIG, type IndicatorKey, type Season } from "@/lib/config";
import { SEASON_NAME } from "@/lib/format";
import { setState, useUI } from "@/lib/store";
import type { Confidence } from "@/lib/types";
import MapTools from "./MapTools";

const CONFS: Array<[Confidence, string]> = [["high", "Haute"], ["medium", "Moyenne"]];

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

export default function DisplaySettings() {
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const ind = CONFIG.indicators[indicator];

  const toggleConf = (c: Confidence) => {
    if (conf.includes(c) && conf.length === 1) return; // keep at least one
    setState({ conf: conf.includes(c) ? conf.filter((x) => x !== c) : [...conf, c] });
  };

  return (
    <div className="display-settings">
      <p className="dock-lede">Couleur des douars, seuil de lecture et qualité de position.</p>

      {IND_GROUPS.map((g) => (
        <section className="ds-sec" key={g.label}>
          <h3>{g.label}</h3>
          <div className="ds-grid">
            {g.items.map(([k, label, title]) => (
              <button
                key={k}
                type="button"
                className={`ds-btn${indicator === k ? " on" : ""}`}
                aria-pressed={indicator === k}
                title={title}
                onClick={() => setState({ indicator: k })}
              >{label}</button>
            ))}
          </div>
        </section>
      ))}

      <section className="ds-sec">
        <h3>Confiance de géolocalisation</h3>
        <div className="ds-chips">
          {CONFS.map(([k, label]) => (
            <button
              key={k}
              type="button"
              className={conf.includes(k) ? "on" : ""}
              aria-pressed={conf.includes(k)}
              onClick={() => toggleConf(k)}
            >{label}</button>
          ))}
        </div>
      </section>

      {ind.winterOnly && season !== "winter" && (
        <div className="ds-hint" role="note">
          <b>❄ {ind.label.split(" (")[0]} = hiver</b>
          <p>Les couleurs des douars ne changent pas avec la saison. Les temps de trajet, eux, existent pour chaque saison.</p>
          <button
            type="button"
            onClick={() => setState({ indicator: indicator === "school_eari" ? "school" : "health" })}
          >Voir le temps {indicator === "school_eari" ? "à l'école" : "au centre de santé"} en {SEASON_NAME[season]}</button>
        </div>
      )}

      <div className="ds-foot">
        Seuil santé {CONFIG.thresholdMin} min · école {CONFIG.scenarios.school.defaults.threshold} min
      </div>
      <div className="ds-divider" />
      <MapTools />
    </div>
  );
}
