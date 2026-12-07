"use client";
// Root shell: loads the shared data once, keeps the map/sidebar mounted, and
// renders the page that matches the current route. Each sidebar item is a real
// Next.js page, not an in-page view switch.
import { useEffect, useLayoutEffect } from "react";
import { loadAll } from "@/lib/data";
import { getState, selectDouar, setState, useUI, type View } from "@/lib/store";
import BriefView from "./BriefView";
import ListView from "./ListView";
import MapDock from "./MapDock";
import MapView from "./MapView";
import MethodView from "./MethodView";
import AssistantView from "./AssistantView";
import GlobalAssistant from "./GlobalAssistant";
import OverviewView from "./OverviewView";
import ScenariosView from "./ScenariosView";
import Sidebar from "./Sidebar";
import TopBar from "./TopBar";

const VIEWS = ["dash", "assistant", "map", "scen", "list", "brief", "method"] as const;
const PAGE_TITLES: Record<View, string> = {
  dash: "Dashboard",
  assistant: "Assistant",
  map: "Carte d'enclavement",
  list: "Douars prioritaires",
  scen: "Scénarios d'investissement",
  brief: "Fiche de synthèse",
  method: "Méthode & limites",
};
let loading: Promise<void> | null = null; // one load, even when React runs effects twice in dev

export default function Dashboard({ page }: { page: View }) {
  const data = useUI((s) => s.data);
  const loadError = useUI((s) => s.loadError);

  useEffect(() => {
    if (getState().data || loading) return;
    loading = loadAll()
      .then((d) => {
        setState({ data: d });
        // Select the most isolated high-confidence douar (EARI rank, same as the list).
        const first = d.villages.filter((v) => v.geolocation_confidence === "high")
          .sort((a, b) => (a.eari_rank ?? a.isolation_rank ?? 1e9) - (b.eari_rank ?? b.isolation_rank ?? 1e9))[0];
        if (first) selectDouar(first.douar_code, { open: false });
      })
      .catch((err: Error) => { console.error(err); setState({ loadError: err.message }); });
  }, []);

  // Keep the MapView interaction model in sync with the route, and let the
  // existing CSS show/hide page-specific layers.
  useEffect(() => {
    if (getState().view === page) return;
    setState({ view: page, pin: null, sites: page === "scen" ? getState().sites : [] });
  }, [page]);

  useLayoutEffect(() => {
    for (const v of VIEWS) document.body.classList.toggle(`view-${v}`, page === v);
    const place = () => {
      const bar = Array.from(document.querySelectorAll<HTMLElement>(".top")).find((el) => getComputedStyle(el).display !== "none");
      const b = bar ? bar.getBoundingClientRect().bottom : 6;
      document.documentElement.style.setProperty("--top", `${Math.round(b + 10)}px`);
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [page, data]);

  if (loadError) {
    return (
      <div className="error glass-strong">
        <b>Impossible de charger les données.</b><br />{loadError}<br /><br />
        Vérifie que <code>npm run build</code> a bien copié les données (dossier <code>public/data</code>) :
        le dossier <code>output/handoff</code> du dépôt doit exister à côté de <code>dashboard/</code>.
      </div>
    );
  }
  if (!data) return <div className="loading">Chargement des données…</div>;

  const withMap = page === "map" || page === "scen";

  return (
    <div className={`app app-${page}`}>
      {withMap && (
        <main className="map-main">
          <h1 className="sr-only">{PAGE_TITLES[page]}</h1>
        </main>
      )}
      {withMap && <MapView />}
      <Sidebar />
      {page === "dash" && <OverviewView />}
      {page === "assistant" && <AssistantView />}
      {page === "map" && <><TopBar /><MapDock /></>}
      {page === "list" && <ListView />}
      {page === "scen" && <ScenariosView />}
      {page === "brief" && <BriefView />}
      {page === "method" && <MethodView />}
      {data.warning && <div className="error glass-strong" onClick={() => setState({ data: { ...data, warning: undefined } })}>{data.warning}</div>}
      <GlobalAssistant />
    </div>
  );
}
