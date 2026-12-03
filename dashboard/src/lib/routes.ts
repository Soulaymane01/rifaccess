// « Trajet » itineraries of the douar card, built from the team's Stage 05
// two-leg access engine. One file per province and destination, loaded once and
// only when needed.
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

const PROVINCE_SLUG: Record<string, string> = {
  "Chefchaouen": "chefchaouen",
  "Tanger-Assilah": "tanger-assilah",
  "M'diq-Fnideq": "mdiq-fnideq",
  "Fahs-Anjra": "fahs-anjra",
  "Al Hoceima": "al_hoceima",
  "Larache": "larache",
  "Tétouan": "tétouan",
  "Ouezzane": "ouezzane",
};

const docs = new Map<string, Promise<RouteDoc | null>>();

function slug(province: string): string {
  return PROVINCE_SLUG[province] ?? "chefchaouen";
}

function file(province: string, kind: RouteKind): string {
  return `routes/${slug(province)}/${kind}.json`;
}

/** Start loading one province/destination in the background (hover/focus/click). */
export function prefetchRoute(kind: RouteKind, province: string): void {
  void loadRoutes(kind, province);
}

export function loadRoutes(kind: RouteKind, province: string): Promise<RouteDoc | null> {
  const key = `${slug(province)}:${kind}`;
  let doc = docs.get(key);
  if (!doc) {
    doc = fetch(CONFIG.layersBase + file(province, kind))
      .then((r) => (r.ok ? (r.json() as Promise<RouteDoc>) : null))
      .catch(() => null);
    docs.set(key, doc);
  }
  return doc;
}

/** Route of one douar to its nearest hospital, health centre or school for a season. */
export async function getRoute(douar: string, kind: RouteKind, season: Season, province: string): Promise<Route | null> {
  const d = await loadRoutes(kind, province);
  const e = d?.douars[douar];
  if (!e) return null;
  const s = e.seasons[season] ?? e.seasons.winter;
  const geom = e.geoms[s?.g ?? -1];
  if (!s || !geom) return null;
  return { ...geom, ...s };
}
