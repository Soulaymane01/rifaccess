// « Trajet » itineraries of the douar card, built from the team's Stage 05 two-leg
// access engine and served as static JSON layers. Each destination has its own
// file, loaded once and only when needed.
import { CONFIG, type Season } from "./config";
import type { RouteKind } from "./types";

type LL = [number, number];

export interface RouteGeom {
  w1: LL[];              // walk: douar -> road gateway
  d: LL[];               // drive: gateway -> destination gateway (empty for a direct walk)
  w2: LL[];              // walk: gateway -> destination
  dest: LL;              // destination coordinates
  name: string;          // destination name
}

export interface RouteSeason {
  g: number;             // index in geoms
  walk: number;          // total walking minutes
  drive: number;         // driving minutes
  t: number;             // total minutes
}

export interface RouteEntry {
  geoms: RouteGeom[];
  seasons: Record<Season, RouteSeason>;
}

interface RouteDoc {
  douars: Record<string, RouteEntry>;
}

export type Route = RouteGeom & RouteSeason;

const FILES: Record<RouteKind, string> = {
  hospital: "routes-hospital.json",
  health: "routes-health.json",
  school: "routes-school.json",
};

const docs = new Map<RouteKind, Promise<RouteDoc | null>>();

/** Start loading one destination in the background (hover/focus/click). */
export function prefetchRoute(kind: RouteKind): void {
  void loadRoutes(kind);
}

export function loadRoutes(kind: RouteKind): Promise<RouteDoc | null> {
  let doc = docs.get(kind);
  if (!doc) {
    doc = fetch(CONFIG.layersBase + FILES[kind])
      .then((r) => (r.ok ? (r.json() as Promise<RouteDoc>) : null))
      .catch(() => null);
    docs.set(kind, doc);
  }
  return doc;
}

/** Route of one douar to its nearest hospital, health centre or school for a season. */
export async function getRoute(douar: string, kind: RouteKind, season: Season): Promise<Route | null> {
  const d = await loadRoutes(kind);
  const e = d?.douars[douar];
  if (!e) return null;
  const s = e.seasons[season] ?? e.seasons.winter;
  const geom = e.geoms[s?.g ?? -1];
  if (!s || !geom) return null;
  return { ...geom, ...s };
}
