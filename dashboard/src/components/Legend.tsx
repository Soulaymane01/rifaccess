"use client";
// Map legend: what the douar circles mean, the access-time background, and one switch per map layer.
import type { ReactNode } from "react";
import { CONFIG } from "@/lib/config";
import { facilityIcon } from "@/lib/facilityIcon";
import { fmt, SEASON_NAME } from "@/lib/format";
import { focusMode, setState, useUI, type UIState } from "@/lib/store";

type LayerKey = keyof UIState["layers"];

/** 0 -> "0", 30 -> "30 min", 120 -> "2 h". */
const tick = (min: number, unit = true) => (min >= 60 && min % 60 === 0 ? `${min / 60} h` : unit ? `${fmt(min)} min` : fmt(min));

function Switch({ on, label, onChange }: { on: boolean; label: string; onChange: (on: boolean) => void }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={label} className={`sw${on ? "" : " off"}`} onClick={() => onChange(!on)} />;
}

function Icon({ type }: { type: string }) {
  const ic = facilityIcon(type);
  return ic ? <img src={ic.url} width={16} height={16} alt="" /> : <span className="lg-dot" style={{ background: CONFIG.facilityTypes[type]?.color }} />;
}

const LayersIcon = () => (
  <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="lg-ic">
    <path d="M8 2 L14.5 5.5 L8 9 L1.5 5.5 Z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
    <path d="M1.5 8.5 L8 12 L14.5 8.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
  </svg>
);
const Chev = ({ up }: { up: boolean }) => (
  <svg className="chev" width="10" height="10" viewBox="0 0 10 10" aria-hidden="true" style={up ? undefined : { transform: "rotate(180deg)" }}>
    <path d="M2 6.5 L5 3.5 L8 6.5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export default function Legend() {
  const data = useUI((s) => s.data)!;
  const indicator = useUI((s) => s.indicator);
  const season = useUI((s) => s.season);
  const layers = useUI((s) => s.layers);
  const open = useUI((s) => s.legendOpen);
  const focus = useUI((s) => focusMode(s.indicator, s.mapAll));
  const ind = CONFIG.indicators[indicator];
  const st = ind.stops;
  const access = data.access;
  const setLayer = (k: LayerKey, on: boolean) => setState({ layers: { ...layers, [k]: on } });

  if (!open) {
    return (
      <section className="glass legend map-only mini" id="legend">
        <button className="mini-btn" aria-expanded={false} onClick={() => setState({ legendOpen: true })}>
          <LayersIcon />Légende et couches
          <span className="mini-ramp" style={{ background: `linear-gradient(90deg,${CONFIG.rampColors.join(",")})` }} />
          <Chev up={false} />
        </button>
      </section>
    );
  }

  const indSeason = ind.winterOnly ? "hiver" : SEASON_NAME[season];
  const note = `Ronds : un rond par douar, coloré selon « ${ind.label.toLowerCase()} » (${indSeason}), taille selon la population ; rond pâle = position peu fiable.`
    + (access ? ` Fond : temps de trajet jusqu'au centre de santé le plus proche, calculé tous les 90 m par le moteur d'accès (étape 05), ${season === "summer" ? "en été" : "en hiver modéré"}${season === "severe" ? " (il n'existe pas de carte pour la neige forte)" : ""}.` : "")
    + ` Seuil de politique : ${CONFIG.thresholdMin} min en hiver jusqu'au centre de santé.`;

  const rows: Array<{ k: LayerKey; label: string; icon: ReactNode; show: boolean }> = [
    { k: "health", label: "Centres de santé", icon: <Icon type="health_centre" />, show: !!data.facilities },
    { k: "hospital", label: "Hôpitaux", icon: <Icon type="hospital" />, show: !!data.facilities },
    { k: "schools", label: "Écoles et collèges", icon: <Icon type="primary_school" />, show: !!data.facilities },
    { k: "communes", label: "Limites des communes", icon: <span className="lg-commune" />, show: !!data.communeGeo },
  ];

  return (
    <section className="glass legend map-only" id="legend">
      <div className="lg-top">
        <button className="lg-title" aria-expanded onClick={() => setState({ legendOpen: false })}><LayersIcon />Légende et couches</button>
        <span className="info" tabIndex={0} title={note} aria-label={note}>ⓘ</span>
        <button className="lg-close" aria-label="Réduire la légende" onClick={() => setState({ legendOpen: false })}><Chev up /></button>
      </div>

      {focus ? (
        <div className="lg-sec">
          <div className="lg-h">Priorité d&apos;accès</div>
          <div className="lg-st">Un rond par douar · {ind.label.toLowerCase()} (hiver)</div>
          <div className="lg-row first"><span className="lg-top20" /><span className="n">20 % les plus isolés · taille = population</span></div>
          <div className="lg-row"><span className="lg-other" /><span className="n">autres douars</span></div>
          <div className="lg-small">Cliquez un rond pour voir le douar · ⚙ Filtres › « Colorer tous les douars »</div>
        </div>
      ) : (
      <div className="lg-sec">
        <div className="lg-h">{ind.unit === "/100" ? "Priorité d'accès" : "Temps de trajet des douars"}</div>
        <div className="lg-st">Un rond par douar · {ind.label.toLowerCase()} ({indSeason})</div>
        <div className="ramp" style={{ background: `linear-gradient(90deg,${CONFIG.rampColors.join(",")})` }} />
        <div className="ramp-labels">
          {ind.unit === "/100"
            ? <><span>accessible</span><span>très isolé</span></>
            : <><span>{tick(st[0], false)}</span><span>{tick(st[2])}</span><span>{tick(st[3])}+</span></>}
        </div>
        <div className="lg-small"><span className="lg-faded" />pâle = position peu fiable · taille = population</div>
      </div>
      )}

      <div className="lg-sec">
        <div className="lg-h">Équipements</div>
        {rows.filter((r) => r.show && r.k !== "communes").map((r) => (
          <div key={r.k} className="lg-row">
            {r.icon}<span className="n">{r.label}</span>
            <Switch on={layers[r.k]} label={`Afficher : ${r.label}`} onChange={(on) => setLayer(r.k, on)} />
          </div>
        ))}
      </div>

      <div className="lg-sec">
        <div className="lg-h">Éléments géographiques</div>
        {rows.filter((r) => r.show && r.k === "communes").map((r) => (
          <div key={r.k} className="lg-row">
            {r.icon}<span className="n">{r.label}</span>
            <Switch on={layers[r.k]} label={`Afficher : ${r.label}`} onChange={(on) => setLayer(r.k, on)} />
          </div>
        ))}
        {access && (
        <div className="lg-geo">
          <div className="lg-row first">
            <span className="lg-sq" style={{ background: "linear-gradient(90deg,#2ea078,#f0be3c,#c81e32)", borderColor: "transparent" }} /><span className="n">Fond : temps au centre de santé</span>
            <Switch on={layers.access} label="Afficher le fond des temps d'accès" onChange={(on) => setLayer("access", on)} />
          </div>
          {layers.access && (
            <>
              <div className="ramp" style={{ opacity: 0.85, background: `linear-gradient(90deg,${access.colors.map((c, i) => `${c} ${[0, 12.5, 25, 50, 75, 100][i]}%`).join(",")})` }} />
              <div className="ramp-labels"><span>0</span><span>30</span><span>1 h</span><span>2 h</span><span>4 h+</span></div>
            </>
          )}
        </div>
      )}

      </div>

      <div className="lg-sec">
        <div className="lg-h">Contraintes pour construire</div>
        {(Object.keys(CONFIG.constraintLayers) as Array<keyof typeof CONFIG.constraintLayers>).map((k) => {
          const c = CONFIG.constraintLayers[k];
          const sw = k === "rivers" ? <span className="lg-line" style={{ background: c.color }} />
            : k === "flood" ? <span className="lg-sq" style={{ background: "linear-gradient(90deg,#60a5fa,#1e40af)" }} />
            : <span className="lg-sq" style={{ background: `${c.color}55`, borderColor: c.color }} />;
          return (
            <div key={k} className="lg-row" title={`Source : ${c.source}. Signal à vérifier sur le terrain, pas une interdiction.`}>
              {sw}<span className="n">{c.label}</span>
              <Switch on={layers[k]} label={`Afficher : ${c.label}`} onChange={(on) => setLayer(k, on)} />
            </div>
          );
        })}
        {layers.flood && <div className="lg-small">bleu foncé = crue de 100 ans · bleu clair = crue de 500 ans seulement</div>}
      </div>

    </section>
  );
}
