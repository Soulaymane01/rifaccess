"use client";
// Single right-side map panel. Replaces the floating legend, distribution and
// place cards: a slim tab rail that expands into one clean panel.
import { useEffect } from "react";
import { CONFIG } from "@/lib/config";
import { closeCard, setState, useUI, type DockTab } from "@/lib/store";
import { PlaceDetails } from "./Card";
import DisplaySettings from "./DisplaySettings";
import DistContent from "./DistPanel";
import DockAssistant from "./DockAssistant";
import LegendContent from "./Legend";
import { DockIcon, type DockIconName } from "./icons";

const TABS: Array<{ id: DockTab; label: string; hint: string; icon: DockIconName }> = [
  { id: "place", label: "Lieu", hint: "Fiche du douar ou de la commune", icon: "place" },
  { id: "legend", label: "Légende", hint: "Couleurs, fonds et couches", icon: "legend" },
  { id: "dist", label: "Répartition", hint: "Qui est isolé ?", icon: "distribution" },
  { id: "display", label: "Affichage", hint: "Indicateur et confiance", icon: "display" },
  { id: "assistant", label: "Assistant", hint: "Copilote, missions et raccourcis", icon: "assistant" },
];

export default function MapDock() {
  const data = useUI((s) => s.data)!;
  const selected = useUI((s) => s.selected);
  const commune = useUI((s) => s.commune);
  const season = useUI((s) => s.season);
  const indicator = useUI((s) => s.indicator);
  const dock = useUI((s) => s.dock);
  const v = selected ? data.byCode.get(selected) : undefined;
  const c = !v && commune ? data.communeByCode.get(commune) : undefined;
  const hasPlace = !!v || !!c;
  const winterHint = CONFIG.indicators[indicator].winterOnly && season !== "winter";
  const meta = TABS.find((t) => t.id === dock.tab) ?? TABS[0];

  // Map controls use this body class to step aside when the panel is open.
  useEffect(() => {
    document.body.classList.toggle("dock-open", dock.open);
    return () => document.body.classList.remove("dock-open");
  }, [dock.open]);

  const choose = (tab: DockTab) => setState((s) => ({
    dock: { open: s.dock.tab === tab ? !s.dock.open : true, tab },
  }));
  const collapse = () => setState((s) => ({ dock: { ...s.dock, open: false } }));

  return (
    <aside className={`map-dock${dock.open ? " open" : ""}`} aria-label="Panneau de la carte">
      <div className="dock-rail" role="tablist" aria-orientation="vertical" aria-label="Sections du panneau">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            id={`dock-tab-${tab.id}`}
            type="button"
            role="tab"
            className={`dock-tab${dock.open && dock.tab === tab.id ? " on" : ""}`}
            aria-selected={dock.open && dock.tab === tab.id}
            aria-controls="map-dock-panel"
            aria-label={tab.label}
            title={tab.label}
            onClick={() => choose(tab.id)}
          >
            <DockIcon name={tab.icon} />
            {tab.id === "place" && hasPlace && (!dock.open || dock.tab !== "place") && <i className="dock-dot" aria-hidden="true" />}
            {tab.id === "display" && winterHint && (!dock.open || dock.tab !== "display") && <i className="dock-dot" aria-hidden="true" />}
            <span className="dock-tab-label" aria-hidden="true">{tab.label}</span>
            <span className="dock-tip">{tab.label}</span>
          </button>
        ))}
      </div>

      {dock.open && (
        <section className="dock-panel" id="map-dock-panel" role="tabpanel" aria-labelledby={`dock-tab-${dock.tab}`}>
          <header className="dock-head">
            <div className="dock-head-text">
              <h2>{meta.label}</h2>
              <p>{meta.hint}</p>
            </div>
            <div className="dock-head-btns">
              {dock.tab === "place" && hasPlace && (
                <button type="button" className="dock-x" title="Effacer la sélection" aria-label="Effacer la sélection" onClick={closeCard}>✕</button>
              )}
              <button type="button" className="dock-collapse" title="Réduire le panneau" aria-label="Réduire le panneau" onClick={collapse}>›</button>
            </div>
          </header>
          <div className="dock-body">
            {dock.tab === "place" && (hasPlace ? <PlaceDetails /> : (
              <div className="dock-empty">
                <DockIcon name="place" size={26} />
                <b>Aucun lieu sélectionné</b>
                <p>Cliquez sur un douar ou une commune sur la carte, ou utilisez la recherche.</p>
              </div>
            ))}
            {dock.tab === "legend" && <LegendContent />}
            {dock.tab === "dist" && <DistContent />}
            {dock.tab === "display" && <DisplaySettings />}
            {dock.tab === "assistant" && <DockAssistant />}
          </div>
        </section>
      )}
    </aside>
  );
}
