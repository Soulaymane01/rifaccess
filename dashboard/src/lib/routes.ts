// « Trajet » itineraries of the douar card (built by dashboard/scripts/make_routes.py from the team's access engine).
// The file is loaded once, only when a « Trajet » button is clicked.
import { CONFIG, type Season } from "./config";

type LL = [number, number];
export interface RouteGeom { w1: LL[]; d: LL[]; w2: LL[]; dest: LL; name: string }
export interface RouteSeason { g: number; walk: number; drive: number; t: number }
interface RouteEntry { geoms: RouteGeom[]; seasons: Record<Season, RouteSeason> }
interface RoutesDoc { douars: Record<string, { health: RouteEntry; school: RouteEntry }> }

let doc: Promise<RoutesDoc | null> | null = null;

export function loadRoutes(): Promise<RoutesDoc | null> {
  if (!doc) {
    doc = fetch(CONFIG.layersBase + "routes.json")
      .then((r) => (r.ok ? (r.json() as Promise<RoutesDoc>) : null))
      .catch(() => null);
  }
  return doc;
}

/** Route of one douar to its nearest health centre or school for a season; null when the file or the douar is missing. */
export async function getRoute(douar: string, kind: "health" | "school", season: Season): Promise<(RouteGeom & RouteSeason) | null> {
  const d = await loadRoutes();
  const e = d?.douars[douar]?.[kind];
  if (!e) return null;
  const s = e.seasons[season] ?? e.seasons.winter;
  return { ...e.geoms[s.g], ...s };
}
