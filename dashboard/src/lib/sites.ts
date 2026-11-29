// Screening flags of a candidate site (Stage 05c): protected area, forest, river, flood zones.
// D-027 (contract 1.4.0): protected areas and the JRC 100-year flood zone are EXCLUDED from the scenarios ("warn");
// forest, river within 100 m and the 500-year flood zone are flags to check ("info").
// The suitability score is never shown (contract rule).
import { fmt } from "./format";
import type { Row } from "./types";

export type FlagLevel = "warn" | "info";
export interface SiteFlag { level: FlagLevel; text: string; hint: string }

export function siteFlags(k?: Row): SiteFlag[] {
  if (!k) return [];
  const out: SiteFlag[] = [];
  if (k.flood_zone_100yr_jrc === 1) out.push({ level: "warn", text: "🌊 zone inondable (100 ans) · exclu", hint: "Crue centennale (JRC) : site exclu d'office des scénarios (décision D-027)" });
  else if (k.flood_zone_500yr_jrc === 1) out.push({ level: "info", text: "🌊 crue de 500 ans", hint: "Inondable seulement pour une crue de 500 ans (JRC) : signal à vérifier, pas une exclusion" });
  if (k.in_protected_area_osm === 1) {
    const name = String(k.protected_area_name_osm || "aire protégée").replace(/[؀-ۿ].*$/, "").trim();
    out.push({ level: "warn", text: `🏞 ${name} · exclu`, hint: `Site dans une aire protégée (OSM) : ${k.protected_area_name_osm || ""}. Exclu d'office des scénarios (décision D-027)` });
  }
  if (k.in_forest_osm === 1) out.push({ level: "info", text: "🌲 forêt", hint: "Couvert forestier selon OSM (pas le cadastre forestier officiel)" });
  if (k.near_river_100m === 1) out.push({ level: "info", text: `〰 rivière à ${fmt(k.dist_river_m)} m`, hint: "Proximité d'un cours d'eau (OSM) — ce n'est pas une zone inondable" });
  return out;
}

/** Colour class of a candidate site on the map: r = excluded (100-year flood or protected area), o = flag to check, g = none. */
export function siteClass(k: Row): "r" | "o" | "g" {
  const f = siteFlags(k);
  return f.some((x) => x.level === "warn") ? "r" : f.length ? "o" : "g";
}

export const SITE_COLORS = { g: "#94a3b8", o: "#f59e0b", r: "#dc2626" } as const;
