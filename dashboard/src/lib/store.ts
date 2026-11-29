// Tiny global store (React useSyncExternalStore) for UI state shared by the panels and the map.
import { useSyncExternalStore } from "react";
import { CONFIG, type IndicatorKey, type Objective, type ScenType, type Season } from "./config";
import type { Confidence, DataBundle, ScenData, Site } from "./types";
import type { GainResult } from "./reach";

export type View = "map" | "list" | "scen" | "brief" | "method";
/** Introduction only: which map layers are revealed (satellite only → relief → roads → douars → services); "" = normal map. */
export type CineStage = "" | "raw" | "relief" | "roads" | "douars" | "services" | "plan";
/** « Trajet » of the douar card: itinerary drawn on the map to the nearest health centre or school. */
export type RouteKind = "health" | "school";

export interface UIState {
  data: DataBundle | null;
  loadError: string | null;
  view: View;
  season: Season;
  indicator: IndicatorKey;
  conf: Confidence[];
  scope: "pilot" | "region";
  layers: { access: boolean; communes: boolean; health: boolean; hospital: boolean; schools: boolean; park: boolean; forest: boolean; rivers: boolean; flood: boolean };
  legendOpen: boolean;
  distOpen: boolean;
  cardOpen: boolean;              // douar / commune card expanded (otherwise a small chip)
  selected: string | null;        // douar_code
  commune: string | null;         // commune_code
  pin: string | null;             // douar_code with a search pin
  route: { douar: string; kind: RouteKind } | null; // itinerary drawn on the map (douar card « Trajet »)
  fly: { center?: [number, number]; bounds?: [[number, number], [number, number]]; zoom?: number; padding?: number | { top: number; bottom: number; left: number; right: number }; pitch?: number; bearing?: number; duration?: number; maxZoom?: number; n: number } | null;
  intro: boolean;                 // cinematic introduction shown over the app (once per session)
  cine: CineStage;                // introduction: progressive layer reveal on the map
  list: { commune: string; level: string; conf: Confidence[]; q: string; sort: string; dir: 1 | -1; equity: boolean };
  scen: {
    type: ScenType; budget: number; threshold: number; objective: Objective;
    data: Partial<Record<ScenType, ScenData>>;
    mode: "pre" | "live" | "custom"; live: (ScenData & { budget: number; threshold: number; hc: boolean }) | null;
    custom: { type: ScenType; ids: string[]; budget: number; threshold: number;
      objective?: Objective; origin?: { team: boolean; id: string; status: string };
      info?: { nNeed: number; needPeople: number; nSites: number } } | null; // manual plan applied from the site picker
    picker: boolean;                // site-selection drawer open
    draft: string[];                // sites ticked in the picker (not applied yet)
    focus: string;                  // candidate shown in detail (picker and map)
    compareOpen: boolean;           // scenario comparison panel unfolded
    replacing: string;              // picker: the selected site that the next ticked candidate replaces
    showPriority: boolean;          // map: priority douars (top 20 % EARI) still beyond the threshold
    showLinks: boolean;             // map: straight site → douar links (not road routes)
    liveOpen: boolean; liveMsg: string; loading: boolean;
    planOpen: boolean;              // the selected plan's tile is unfolded
    showCandidates: boolean;        // show the candidate sites (eligible, near an existing facility, excluded; never the suitability score)
    showFacilities: boolean;        // show existing facilities on the scenarios map (hidden by default to declutter)
    menu: "" | "edit" | "opts";     // which popover of the compact scenario bar is open
    compare: "before" | "after";    // map shows the situation today or with the selected plan
    gainList: boolean;              // list of douars that gain access is unfolded
    showAll: boolean;               // scenarios map: also show the douars the plan does not change
  };
  mapAll: boolean;                // map view: colour every douar (otherwise EARI views highlight the top 20 % only)
  mbarMenu: "" | "ind" | "filters"; // open popover of the map's bottom bar
  sites: Site[];                  // sites currently drawn on the map (scenarios view)
  gain: GainResult | null;        // douars brought under the threshold by the selected plan
  brief: { commune: string };
}

// Map: located douars only (the team keeps the 212 unlocated douars off the map). List: also the unlocated ones.
const ALL_CONF: Confidence[] = ["high", "medium"];
const LIST_CONF: Confidence[] = ["high", "medium", "unlocated"];

/** The introduction plays on the first visit of the browser session; sessionStorage can be unavailable (private mode). */
const INTRO_KEY = "rifaccess:intro-seen";
function introPending(): boolean {
  if (typeof window === "undefined") return false;
  try { return window.sessionStorage.getItem(INTRO_KEY) !== "1"; } catch { return true; }
}
export function markIntroSeen(): void {
  try { window.sessionStorage.setItem(INTRO_KEY, "1"); } catch { /* storage unavailable: the intro may play again */ }
}

let state: UIState = {
  data: null, loadError: null, view: "map", season: "winter", indicator: "eari", conf: ALL_CONF, scope: "pilot",
  layers: { ...CONFIG.layers }, legendOpen: false, distOpen: false, cardOpen: false, selected: null, commune: null, pin: null, route: null, fly: null, intro: introPending(), cine: "",
  list: { commune: "", level: "", conf: LIST_CONF, q: "", sort: "eari_rank", dir: 1, equity: false },
  scen: { type: "health", ...CONFIG.scenarios.health.defaults, objective: "balanced", data: {}, mode: "pre", live: null, liveOpen: false, liveMsg: "", loading: false, planOpen: true, showCandidates: false, showFacilities: false, menu: "", compare: "after", gainList: false, showAll: false,
    custom: null, picker: false, draft: [], focus: "", compareOpen: false, replacing: "", showPriority: true, showLinks: true },
  mapAll: false, mbarMenu: "",
  sites: [], gain: null, brief: { commune: "" },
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

export function bounds(pts: Array<{ lon: number; lat: number }>, pad = 0): [[number, number], [number, number]] {
  const ok = pts.filter((p) => Number.isFinite(p.lon) && Number.isFinite(p.lat)); // unlocated douars have no coordinates
  const lons = ok.map((p) => p.lon), lats = ok.map((p) => p.lat);
  return [[Math.min(...lons) - pad, Math.min(...lats) - pad], [Math.max(...lons) + pad, Math.max(...lats) + pad]];
}

export function selectDouar(code: string, opts: { fly?: boolean; pin?: boolean; open?: boolean } = {}): void {
  const v = state.data?.byCode.get(code); if (!v) return;
  setState({
    selected: code, commune: null, pin: opts.pin ? code : null, cardOpen: opts.open ?? true,
    route: state.route?.douar === code ? state.route : null,
    fly: opts.fly && Number.isFinite(v.lon) && Number.isFinite(v.lat) ? nextFly({ center: [v.lon, v.lat], zoom: 13, pitch: 55 }) : state.fly,
  });
}

export function selectCommune(code: string, fly = true): void {
  const d = state.data; if (!d || !d.communeByCode.get(code)) return;
  const pts = d.villages.filter((v) => v.commune_code === code && Number.isFinite(v.lon));
  setState({
    commune: code, selected: null, pin: null, route: null, cardOpen: true,
    fly: fly && pts.length ? nextFly({ bounds: bounds(pts), padding: { top: 120, bottom: 260, left: 520, right: 400 }, pitch: 50, maxZoom: 12.5 }) : state.fly,
  });
}

export function closeCard(): void { setState({ selected: null, commune: null, pin: null, route: null }); }

/**
 * « Trajet » buttons of the douar card: go to the access map (first map view) and draw the itinerary.
 * A second click on the same button hides it. The map frames the route once it is loaded (see MapView).
 */
export function showRoute(douar: string, kind: RouteKind): void {
  const same = state.route?.douar === douar && state.route.kind === kind;
  setState({ view: "map", selected: douar, cardOpen: true, route: same ? null : { douar, kind } });
}

/** Bounds of the Chefchaouen pilot douars, for the default and reset camera (spec: focus on the pilot territory). */
export function pilotBounds(): [[number, number], [number, number]] | null {
  const vs = state.data?.villages.filter((v) => v.lon != null && v.lat != null);
  return vs && vs.length ? bounds(vs, 0.015) : null;
}

/**
 * Default / "recentre on the pilot" camera: frame the Chefchaouen pilot territory so it fills the map,
 * leaving room for the floating panels (left nav, top search, bottom bar). Falls back to the fixed view
 * before the data is loaded. 3D pitch is kept for the terrain look.
 */
/** Room left around the pilot for the floating panels: desktop columns, or the stacked mobile layout. */
function homePadding() {
  const narrow = typeof window !== "undefined" && window.matchMedia("(max-width: 860px)").matches;
  return narrow ? { top: 250, bottom: 250, left: 12, right: 60 } : { top: 130, bottom: 80, left: 250, right: 60 };
}

export function flyHome(): void {
  const b = pilotBounds();
  setState({ fly: b
    ? nextFly({ bounds: b, padding: homePadding(), pitch: 44, maxZoom: 12 })
    : nextFly({ center: CONFIG.view.center, zoom: CONFIG.view.zoom, pitch: CONFIG.view.pitch }) });
}

export function setScope(scope: UIState["scope"]): void {
  const d = state.data;
  if (scope === "region" && d && d.region.length) {
    setState({ scope, fly: nextFly({ bounds: bounds([...d.villages, ...d.region]), padding: 80, pitch: 35 }) });
  } else { setState({ scope }); flyHome(); }
}

export function setView(view: View): void {
  setState({ view, pin: null, sites: view === "scen" ? state.sites : [], route: view === "map" ? state.route : null });
  if (view !== "scen" && !(view === "list" && state.list.commune)) flyHome();
}

/** « Douars prioritaires » row: open the douar on the map (card open, map centred on it when it has coordinates). */
export function openOnMap(code: string): void {
  setState({ view: "map", pin: null, sites: [], route: null });
  selectDouar(code, { fly: true, pin: true, open: true });
}

/** Headline chip "douars sans coordonnées": open the list on the unlocated douars, largest first. */
export function openUnlocated(): void {
  setState((s) => ({ list: { ...s.list, commune: "", level: "", equity: false, q: "", conf: ["unlocated"], sort: "population", dir: -1 } }));
  setView("list");
}

/** "Voir les douars de la commune" from the commune card. */
export function openCommuneList(code: string): void {
  setState((s) => ({ list: { ...s.list, commune: code } }));
  setView("list");
}

/** Frame a plan's sites and the douars they bring under the threshold (« Avant / Après »). */
export function flyToSites(sites: Site[], extra: Array<{ lon: number; lat: number }> = [],
  padding: { top: number; bottom: number; left: number; right: number } = { top: 90, bottom: 260, left: 340, right: 70 }): void {
  if (!sites.length) return;
  const narrow = typeof window !== "undefined" && window.matchMedia("(max-width: 860px)").matches;
  setState({ fly: nextFly({ bounds: bounds([...sites, ...extra], 0.12), padding: narrow ? { top: 40, bottom: 40, left: 20, right: 20 } : padding, pitch: 0, maxZoom: 11 }) }); // 2D: distances read true
}

export function flyToCommuneList(code: string, left = 820): void {
  const d = state.data; if (!d) return;
  const pts = d.villages.filter((v) => v.commune_code === code);
  if (pts.length) setState({ fly: nextFly({ bounds: bounds(pts), padding: { top: 80, bottom: 80, left, right: 380 }, pitch: 45, maxZoom: 12.5 }) });
}

export function flyTo(center: [number, number], zoom = 12.5, pitch = 55): void { setState({ fly: nextFly({ center, zoom, pitch }) }); }

/** « Le message d'abord »: with an EARI indicator, the map shows the top 20 % in red and the other douars as small dots. */
export const focusMode = (indicator: IndicatorKey, mapAll: boolean): boolean => !mapAll && (indicator === "eari" || indicator === "school_eari");

/** Camera move with explicit duration/bearing (used by the introduction). */
export function flyCamera(f: Omit<NonNullable<UIState["fly"]>, "n">): void { setState({ fly: nextFly(f) }); }

/** Replay the cinematic introduction (link in the sidebar). */
export function playIntro(): void { setState({ intro: true }); }
