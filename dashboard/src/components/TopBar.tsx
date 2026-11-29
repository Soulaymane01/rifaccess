"use client";
// Carte d'enclavement — « Le message d'abord »: a headline with the key figures at the top,
// and every map setting gathered in one bar at the bottom (indicator, season, filters).
import { useEffect, useLayoutEffect, useRef } from "react";
import { CONFIG, type IndicatorKey, type Season } from "@/lib/config";
import { fmt, sum } from "@/lib/format";
import { openUnlocated, setScope, setState, useUI } from "@/lib/store";
import type { Confidence, DataBundle } from "@/lib/types";
import SearchBox from "./SearchBox";

const SEASONS: Array<[Season, string, string]> = [
  ["summer", "Été", "en été"],
  ["winter", "Hiver", "en hiver"],
  ["severe", "Neige forte", "par neige forte"],
];
// Map filter: located douars only (the unlocated ones have no coordinates, see the headline chip).
const CONFS: Array<[Confidence, string]> = [["high", "Haute"], ["medium", "Moyenne"]];
// Map colouring, in two groups. The old isolation score is no longer offered here: it stays a reference in « Méthode ».
const IND_GROUPS: Array<{ label: string; items: Array<[IndicatorKey, string, string]> }> = [
  { label: "Priorité", items: [
    ["eari", "Priorité santé (EARI)", "Indice EARI (hiver) : accès aux 5 services, effet de la saison, capacité des centres, amplifié par la vulnérabilité"],
    ["school_eari", "Priorité école (EARI)", "Indice EARI école (hiver) : accès à l'école primaire officielle la plus proche, amplifié par la part d'enfants"],
  ] },
  { label: "Temps de trajet", items: [
    ["health", "Temps au centre de santé", "Temps jusqu'au centre de santé le plus proche"],
    ["hospital", "Temps à l'hôpital", "Temps jusqu'à l'hôpital le plus proche"],
    ["school", "Temps à l'école", "Temps jusqu'à l'école primaire officielle la plus proche"],
    ["road", "Temps à la route", "Marche jusqu'à la route goudronnée la plus proche"],
  ] },
];
const IND_LABEL = Object.fromEntries(IND_GROUPS.flatMap((g) => g.items.map(([k, l]) => [k, l]))) as Record<IndicatorKey, string>;

/** People (health) or children aged 7-12 (school) beyond the threshold, for one season. */
function beyond(data: DataBundle, school: boolean, s: Season): number | null {
  const vs = data.villages;
  if (school) {
    const f = `time_primary_school_${s}_min`, t = CONFIG.scenarios.school.defaults.threshold;
    if (!vs.some((v) => v[f] != null)) return null;
    return Math.floor(sum(vs.filter((v) => (v[f] as number) > t).map((v) => (v.primary_age_population as number | null) ?? 0))); // same rounding as school_plans
  }
  const sev = data.severeSummary;
  if (sev?.pop_beyond_60?.[s] != null) return sev.pop_beyond_60[s];
  if (s === "severe") return null;
  return sum(vs.filter((v) => (v[`time_health_${s}_min`] as number) > CONFIG.thresholdMin).map((v) => v.population));
}

function Headline() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const school = indicator === "school_eari" || indicator === "school";
  const sName = SEASONS.find(([k]) => k === season)![2];
  const unloc = data.villages.filter((v) => v.geolocation_confidence === "unlocated");
  const cur = beyond(data, school, season) ?? beyond(data, school, "winter")!;
  const su = beyond(data, school, "summer"), wi = beyond(data, school, "winter");
  const ratio = su && wi ? wi / su : null;
  const t = school ? CONFIG.scenarios.school.defaults.threshold : CONFIG.thresholdMin;
  const unit = school ? "enfants" : "habitants";
  const located = data.villages.filter((v) => v.geolocation_confidence !== "unlocated");
  const locPop = sum(located.map((v) => (school ? ((v.primary_age_population as number | null) ?? 0) : v.population || 0)));
  const what = school ? `(7-12 ans) vivent à plus de ${t} min d'une école ${sName}.` : `vivent à plus d'${t === 60 ? "1 h" : `${t} min`} d'un centre de santé ${sName}.`;
  return (
    <section className="ins" aria-label="Chiffres clés du territoire">
      <div className="ins-k" title={`${fmt(data.villages.length)} douars dans le pilote`}>Chefchaouen · territoire pilote</div>
      <div className="ins-n"><b>{fmt(cur)}</b> {unit}</div>
      <p className="ins-t">{what}</p>
      <p className="ins-scope" title="Les temps de trajet ne sont calculés que pour les douars localisés (moteur d'accès de l'équipe).">
        soit <b>{fmt((100 * cur) / (locPop || 1))} %</b> des {unit} des <b>{fmt(located.length)}</b> douars localisés
      </p>
      <ul className="ins-rows">
        {unloc.length > 0 && (
          <li><button type="button" className="ins-row ins-unloc" onClick={openUnlocated}
            title="Douars sans coordonnées dans les données de l'équipe (aucune position inventée) : pas de point sur la carte, pas de temps de trajet calculé. Cliquer pour voir la liste.">
            <b>📍 {fmt(unloc.length)}</b><span>douars sans coordonnées · {fmt(sum(unloc.map((v) => v.population)))} hab. →</span>
          </button></li>
        )}
        {ratio != null && ratio > 1.05 && (
          <li><span className="ins-row" title={`${fmt(su)} en été, ${fmt(wi)} en hiver`}>
            <b>×{fmt(ratio, Math.abs(ratio - Math.round(ratio)) < 0.05 ? 0 : 1)}</b><span>d&apos;écart entre l&apos;été et l&apos;hiver</span>
          </span></li>
        )}
      </ul>
    </section>
  );
}

/** Map header (left column of the map HUD): search + key figures. */
export function MapHeader() {
  return (
    <header className="top map-only">
      <SearchBox />
      <Headline />
    </header>
  );
}

/** Analysis toolbar (bottom of the map HUD): indicator, season, filters. */
export function MapBar() {
  const data = useUI((s) => s.data)!;
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const conf = useUI((s) => s.conf);
  const scope = useUI((s) => s.scope);
  const mapAll = useUI((s) => s.mapAll);
  const menu = useUI((s) => s.mbarMenu);
  const barRef = useRef<HTMLDivElement>(null);
  const winterOnly = !!CONFIG.indicators[indicator].winterOnly;
  const eariView = indicator === "eari" || indicator === "school_eari";

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !barRef.current?.contains(e.target as Node)) setState({ mbarMenu: "" });
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [menu]);

  // An open popover reserves its height above the toolbar: the HUD columns move up so no control sits under it.
  useLayoutEffect(() => {
    const hud = document.getElementById("hud");
    if (!hud) return;
    const pop = barRef.current?.querySelector<HTMLElement>(".mb-pop");
    hud.style.setProperty("--pop-h", pop ? `${pop.offsetHeight + 10}px` : "0px");
    return () => { hud.style.setProperty("--pop-h", "0px"); };
  }, [menu]);

  const toggle = (m: "ind" | "filters") => setState({ mbarMenu: menu === m ? "" : m });
  const pickInd = (k: IndicatorKey) => setState({ indicator: k, mbarMenu: "", ...(CONFIG.indicators[k].winterOnly ? { season: "winter" as Season } : {}) });
  const toggleConf = (c: Confidence) => {
    if (conf.includes(c) && conf.length === 1) return; // keep at least one
    setState({ conf: conf.includes(c) ? conf.filter((x) => x !== c) : [...conf, c] });
  };
  const nFilters = (scope === "region" ? 1 : 0) + (conf.length < CONFS.length ? 1 : 0) + (mapAll && eariView ? 1 : 0);

  return (
    <>
      <div className="mapbar map-only" ref={barRef} role="toolbar" aria-label="Réglages de la carte">
        <div className="mb-wrap mb-sec">
          <span className="mb-k" id="mb-k-ind">Indicateur</span>
          <button type="button" className={`mb-btn${menu === "ind" ? " open" : ""}`} aria-haspopup="menu" aria-expanded={menu === "ind"} aria-labelledby="mb-k-ind mb-v-ind" onClick={() => toggle("ind")}>
            <span id="mb-v-ind">{IND_LABEL[indicator] ?? CONFIG.indicators[indicator].label}</span>
            <svg className="chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true"><path d="M2 6.5 L5 3.5 L8 6.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
          {menu === "ind" && (
            <div className="mb-pop glass-strong" role="menu" aria-label="Couleur des douars sur la carte">
              {IND_GROUPS.map((g) => (
                <div key={g.label}>
                  <div className="mb-lbl">{g.label}</div>
                  {g.items.map(([k, label, title]) => (
                    <button key={k} type="button" role="menuitemradio" aria-checked={indicator === k} className={`mb-item${indicator === k ? " on" : ""}`} title={title} onClick={() => pickInd(k)}>
                      <i className="rd" />{label}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>

        <i className="mb-div" aria-hidden="true" />
        <div className="mb-sec">
        <span className="mb-k">Saison</span>
        <div className="mb-seg" role="group" aria-label="Saison">
          {SEASONS.map(([k, label]) => {
            // EARI exists for winter only (team index): another season switches the map to the matching travel time
            // (health centre, or primary school for the school EARI), computed by the team for that season (Stage 05).
            const swap = winterOnly && k !== "winter";
            return (
              <button key={k} type="button" className={season === k ? "on" : ""} aria-pressed={season === k}
                title={swap ? `L'indice EARI est calculé pour l'hiver : la carte passe au temps jusqu'${indicator === "school_eari" ? "à l'école" : "au centre de santé"} ${k === "summer" ? "en été" : "par neige forte"} (moteur d'accès de l'équipe)` : k === "severe" ? "Hiver sévère : forte neige (moteur d'accès, étape 05)" : undefined}
                onClick={() => setState(swap ? { season: k, indicator: indicator === "school_eari" ? "school" : "health" } : { season: k })}>{label}</button>
            );
          })}
        </div>
        </div>
        <i className="mb-div" aria-hidden="true" />

        <div className="mb-wrap">
          <button type="button" className={`mb-btn${menu === "filters" ? " open" : ""}`} aria-haspopup="dialog" aria-expanded={menu === "filters"} onClick={() => toggle("filters")}>
            <svg width="15" height="15" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 4h12M4.5 8h7M7 12h2" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" /></svg>
            Filtres{nFilters > 0 && <span className="mb-n">{nFilters}</span>}
          </button>
          {menu === "filters" && (
            <div className="mb-pop mb-filters glass-strong" role="dialog" aria-label="Filtres de la carte">
              {data.region.length > 0 && (
                <>
                  <div className="mb-lbl">Périmètre</div>
                  <div className="mb-s2">
                    <button type="button" className={scope === "pilot" ? "on" : ""} onClick={() => setScope("pilot")}>Pilote ({fmt(data.villages.length)})</button>
                    <button type="button" className={scope === "region" ? "on" : ""} onClick={() => setScope("region")}>Région TTH ({fmt(data.villages.length + data.region.length)})</button>
                  </div>
                </>
              )}
              <div className="mb-lbl">Confiance de la position</div>
              <div className="mb-chips">
                {CONFS.map(([k, label]) => (
                  <button key={k} type="button" className={conf.includes(k) ? "on" : ""} aria-pressed={conf.includes(k)} onClick={() => toggleConf(k)}>
                    {label} <small>{fmt(data.villages.filter((v) => v.geolocation_confidence === k).length)}</small>
                  </button>
                ))}
              </div>
              {eariView && (
                <button type="button" role="switch" aria-checked={mapAll} className="mb-row" onClick={() => setState({ mapAll: !mapAll })}>
                  <span>Colorer tous les douars<small>sinon : 20 % les plus isolés en rouge, les autres en petits points</small></span>
                  <i className={`sw${mapAll ? "" : " off"}`} aria-hidden="true" />
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

/** Header and toolbar together (kept for other layouts; the map view places them separately in its HUD). */
export default function TopBar() {
  return <><MapHeader /><MapBar /></>;
}
