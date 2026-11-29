"use client";
// Root of the dashboard: loads the data once, then lays out the panels of the current view over the map.
import { useEffect, useLayoutEffect } from "react";
import { loadAll } from "@/lib/data";
import { getState, selectDouar, setState, useUI } from "@/lib/store";
import BriefView from "./BriefView";
import Card from "./Card";
import DistPanel from "./DistPanel";
import Legend from "./Legend";
import ListView from "./ListView";
import MapView from "./MapView";
import MethodView from "./MethodView";
import ScenariosView from "./ScenariosView";
import Sidebar from "./Sidebar";
import { HudControls, HudPolicy, HudZone } from "./hud";
import { MapBar, MapHeader } from "./TopBar";

const VIEWS = ["map", "scen", "list", "brief", "method"] as const;
let loading: Promise<void> | null = null; // one load, even when React runs effects twice in dev

export default function Dashboard() {
  const data = useUI((s) => s.data);
  const loadError = useUI((s) => s.loadError);
  const view = useUI((s) => s.view);

  useEffect(() => {
    if (getState().data || loading) return;
    loading = loadAll()
      .then((d) => {
        setState({ data: d });
        // Select the most isolated high-confidence douar (EARI rank, same as the list); its card starts folded (small chip).
        const first = d.villages.filter((v) => v.geolocation_confidence === "high")
          .sort((a, b) => (a.eari_rank ?? a.isolation_rank ?? 1e9) - (b.eari_rank ?? b.isolation_rank ?? 1e9))[0];
        if (first) selectDouar(first.douar_code, { open: false });
      })
      .catch((err: Error) => { console.error(err); setState({ loadError: err.message }); });
  }, []);

  // The CSS shows or hides panels with body.view-* classes (see globals.css),
  // then floating panels are kept below the top bar, even when it wraps on a narrow screen.
  useLayoutEffect(() => {
    for (const v of VIEWS) document.body.classList.toggle(`view-${v}`, view === v);
    const place = () => {
      const bar = Array.from(document.querySelectorAll<HTMLElement>(".top")).find((el) => getComputedStyle(el).display !== "none");
      const b = bar ? bar.getBoundingClientRect().bottom : 6;
      document.documentElement.style.setProperty("--top", `${Math.round(b + 10)}px`);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [view, data]);

  if (loadError) {
    return (
      <div className="error glass-strong">
        <b>Impossible de charger les données.</b><br />{loadError}<br /><br />
        Vérifie que <code>npm run dev</code> a bien copié les données (dossier <code>public/data</code>) :
        le dossier <code>output/handoff</code> du dépôt doit exister à côté de <code>dashboard/</code>.
      </div>
    );
  }
  if (!data) return <div className="loading">Chargement des données…</div>;

  return (
    <div className="app">
      <MapView />
      <Sidebar />
      {view === "map" && (
        // Map HUD: three zones in one grid, so floating controls never overlap; opening a panel pushes its neighbours.
        <div className="hud" id="hud">
          <HudPolicy />
          <HudZone className="hud-left"><MapHeader /><Legend /><div className="hud-spacer" aria-hidden="true" /><DistPanel /></HudZone>
          <HudZone className="hud-right"><Card /><div className="hud-spacer" aria-hidden="true" /><HudControls /></HudZone>
          <HudZone className="hud-bottom"><MapBar /></HudZone>
        </div>
      )}
      {view === "list" && <ListView />}
      {view === "scen" && <ScenariosView />}
      {view === "brief" && <BriefView />}
      {view === "method" && <MethodView />}
      {data.warning && <div className="error glass-strong" onClick={() => setState({ data: { ...data, warning: undefined } })}>{data.warning}</div>}
    </div>
  );
}
