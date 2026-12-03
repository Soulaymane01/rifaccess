// Tiny global store (React useSyncExternalStore) for UI state shared by the panels and the map.
import { useSyncExternalStore } from "react";
import { CONFIG, type IndicatorKey, type Objective, type ScenType, type Season } from "./config";
import type { AssistantMapFocus } from "./assistant";
import { prefetchRoute } from "./routes";
import type { Confidence, DataBundle, MeasureEstimate, RouteKind, ScenData, Site } from "./types";

export type View = "dash" | "assistant" | "map" | "list" | "scen" | "brief" | "method";
export type DockTab = "place" | "legend" | "dist" | "display" | "assistant";
export type Basemap = "satellite" | "terrain" | "light";

export interface UIState {
  data: DataBundle | null;
  loadError: string | null;
  view: View;
  season: Season;
  indicator: IndicatorKey;
  conf: Confidence[];
  scope: "pilot" | "region";
  layers: { access: boolean; communes: boolean; health: boolean; hospital: boolean; schools: boolean; park: boolean; forest: boolean; rivers: boolean; flood: boolean };
  basemap: Basemap;
  cursor: { lng: number; lat: number } | null;
  measure: { active: boolean; points: Array<[number, number]>; estimate: MeasureEstimate | null };
  dock: { open: boolean; tab: DockTab };
  cardOpen: boolean;              // douar / commune card expanded (otherwise a small chip)
  selected: string | null;        // douar_code
  commune: string | null;         // commune_code
  pin: string | null;             // douar_code with a search pin
  route: { douar: string; kind: RouteKind } | null; // itinerary drawn on the map (douar card « Trajet »)
  fly: { center?: [number, number]; bounds?: [[number, number], [number, number]]; zoom?: number; padding?: number | { top: number; bottom: number; left: number; right: number }; pitch?: number; maxZoom?: number; n: number } | null;
  list: { province: string; commune: string; level: string; conf: Confidence[]; q: string; sort: string; dir: 1 | -1; equity: boolean };
  scen: {
    type: ScenType; province: string; budget: number; threshold: number; objective: Objective;
    data: Partial<Record<ScenType, ScenData>>;
    mode: "pre" | "live"; live: (ScenData & { budget: number; threshold: number; hc: boolean }) | null;
    liveOpen: boolean; liveMsg: string; loading: boolean;
    planOpen: boolean;              // the selected plan's tile is unfolded
    showCandidates: boolean;        // show the 511 candidate sites (screening colours, never the suitability score)
    selectedSite: string | null;    // selected plan site, shown in the Sites tab
  };
  sites: Site[];                  // sites currently drawn on the map (scenarios view)
  brief: { province: string; commune: string };
  copilotOpen: boolean;           // global assistant panel open on any page
  copilotPrompt: string | null;   // question queued by the map dock assistant
}

const ALL_CONF: Confidence[] = ["high", "medium"];

let state: UIState = {
  data: null, loadError: null, view: "dash", season: "winter", indicator: "eari", conf: ALL_CONF, scope: "pilot",
  layers: { ...CONFIG.layers }, basemap: "satellite", cursor: null, measure: { active: false, points: [], estimate: null }, dock: { open: false, tab: "place" }, cardOpen: false, selected: null, commune: null, pin: null, route: null, fly: null,
  list: { province: "", commune: "", level: "", conf: ALL_CONF, q: "", sort: "regional_eari_rank", dir: 1, equity: false },
  scen: { type: "health", province: "Chefchaouen", ...CONFIG.scenarios.health.defaults, objective: "balanced", data: {}, mode: "pre", live: null, liveOpen: false, liveMsg: "", loading: false, planOpen: true, showCandidates: false, selectedSite: null },
  sites: [], brief: { province: "", commune: "" }, copilotOpen: false, copilotPrompt: null,
};

const listeners = new Set<() => void>();
export const getState = (): UIState => state;
export function setState(patch: Partial<UIState> | ((s: UIState) => Partial<UIState>)): void {
  const p = typeof patch === "function" ? patch(state) : patch;
  state = { ...state, ...p };
  listeners.forEach((l) => l());
}
export function subscribe(l: () => void): () => void { listeners.add(l); return () => listeners.delete(l); }

/** Select a slice of the UI state; re-renders only when the slice changes (Object.is). */
export function useUI<T>(selector: (s: UIState) => T): T {
  return useSyncExternalStore(subscribe, () => selector(state), () => selector(state));
}

// ---------- Actions ----------
let flyN = 0;
const nextFly = (f: Omit<NonNullable<UIState["fly"]>, "n">) => ({ ...f, n: ++flyN });

export function bounds(pts: Array<{ lon: number | null; lat: number | null }>, pad = 0): [[number, number], [number, number]] {
  const valid = pts.filter((p): p is { lon: number; lat: number } => p.lon != null && p.lat != null && Number.isFinite(p.lon) && Number.isFinite(p.lat));
  const lons = valid.map((p) => p.lon), lats = valid.map((p) => p.lat);
  if (!lons.length) return [[-6.6, 34.4], [-3.6, 36.0]];
  return [[Math.min(...lons) - pad, Math.min(...lats) - pad], [Math.max(...lons) + pad, Math.max(...lats) + pad]];
}

export function selectDouar(code: string, opts: { fly?: boolean; pin?: boolean; open?: boolean } = {}): void {
  const v = state.data?.byCode.get(code); if (!v) return;
  const hasPoint = v.lon != null && v.lat != null;
  const openCard = opts.open ?? true;
  setState({
    selected: code, commune: null, pin: opts.pin && hasPoint ? code : null, cardOpen: openCard,
    route: state.route?.douar === code ? state.route : null,
    ...(openCard ? { dock: { open: true, tab: "place" as const } } : {}),
    fly: opts.fly && hasPoint ? nextFly({ center: [v.lon as number, v.lat as number], zoom: 13, pitch: 55 }) : state.fly,
  });
}

export function selectCommune(code: string, fly = true): void {
  const d = state.data; if (!d || !d.communeByCode.get(code)) return;
  const pts = d.villages.filter((v) => v.commune_code === code);
  setState({
    commune: code, selected: null, pin: null, route: null, cardOpen: true, dock: { open: true, tab: "place" },
    fly: fly && pts.length ? nextFly({ bounds: bounds(pts), padding: { top: 120, bottom: 260, left: 520, right: 400 }, pitch: 50, maxZoom: 12.5 }) : state.fly,
  });
}

export function closeCard(): void { setState({ selected: null, commune: null, pin: null, route: null }); }

/**
 * « Trajet » buttons of the douar card: show the access map and draw the
 * itinerary. A second click on the same button hides it. MapView frames the
 * route once its geometry is loaded.
 */
export function showRoute(douar: string, kind: RouteKind): void {
  // Detailed itinerary geometries are currently a Chefchaouen pilot layer.
  const v = state.data?.byCode.get(douar);
  if (v?.province && v.province !== "Chefchaouen") return;
  const same = state.route?.douar === douar && state.route.kind === kind;
  if (!same) prefetchRoute(kind);
  setState({
    view: "map", selected: douar, commune: null, cardOpen: true,
    dock: { open: true, tab: "place" },
    route: same ? null : { douar, kind },
    fly: null,
  });
}

export function flyHome(): void { setState({ fly: nextFly({ center: CONFIG.view.center, zoom: CONFIG.view.zoom, pitch: CONFIG.view.pitch }) }); }

export function setScope(scope: UIState["scope"]): void {
  const d = state.data;
  if (scope === "region" && d && d.region.length) {
    setState({ scope, fly: nextFly({ bounds: bounds([...d.villages, ...d.region]), padding: 80, pitch: 35 }) });
  } else { setState({ scope }); flyHome(); }
}

export function flyToSites(sites: Site[], padding: { top: number; bottom: number; left: number; right: number } = { top: 110, bottom: 420, left: 300, right: 80 }): void {
  if (!sites.length) return;
  setState({ fly: nextFly({ bounds: bounds(sites, 0.12), padding, pitch: 45, maxZoom: 11 }) });
}

export function flyToCommuneList(code: string, left = 820): void {
  const d = state.data; if (!d) return;
  const pts = d.villages.filter((v) => v.commune_code === code);
  if (pts.length) setState({ fly: nextFly({ bounds: bounds(pts), padding: { top: 80, bottom: 80, left, right: 380 }, pitch: 45, maxZoom: 12.5 }) });
}

export function flyTo(center: [number, number], zoom = 12.5): void { setState({ fly: nextFly({ center, zoom, pitch: 55 }) }); }

/** Map action returned by the RAG assistant. */
export function focusAssistantMap(focus: AssistantMapFocus): void {
  const singleDouar = focus.douar_codes?.length === 1 ? focus.douar_codes[0] : null;
  const singleCommune = focus.commune_codes?.length === 1 ? focus.commune_codes[0] : null;
  if (singleDouar) { selectDouar(singleDouar, { fly: true, pin: true }); return; }
  if (singleCommune) { selectCommune(singleCommune, true); return; }
  if (focus.bbox && focus.bbox.length === 4) {
    setState({ fly: nextFly({ bounds: [[focus.bbox[0], focus.bbox[1]], [focus.bbox[2], focus.bbox[3]]], padding: { top: 110, bottom: 80, left: 320, right: 440 }, pitch: 45, maxZoom: 11 }) });
    return;
  }
  if (focus.commune_codes?.length) { selectCommune(focus.commune_codes[0], true); return; }
  if (focus.douar_codes?.length) { selectDouar(focus.douar_codes[0], { fly: true, pin: true }); }
}
