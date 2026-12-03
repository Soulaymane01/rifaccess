// RifAccess dashboard — product settings (no data).
// Everything that is a product choice lives here so the team can change it without touching components.

import type { Level, Village } from "./types";

export type Season = "summer" | "winter" | "severe";
export type IndicatorKey = "eari" | "school_eari" | "score" | "health" | "hospital" | "school" | "road";

/** The eight provinces of Tanger-Tétouan-Al Hoceima, in the team's canonical order. */
export const TTH_PROVINCES = [
  "Chefchaouen",
  "Tanger-Assilah",
  "M'diq-Fnideq",
  "Fahs-Anjra",
  "Al Hoceima",
  "Larache",
  "Tétouan",
  "Ouezzane",
] as const;
export type ScenType = "health" | "school";
export type Objective = "efficient" | "balanced" | "equity_first";

export interface Indicator {
  label: string;
  field: string | Record<Season, string>;
  unit: "min" | "/100";
  stops: [number, number, number, number];
  winterOnly?: boolean;
}

export interface ScenarioConfig {
  label: string; one: string; plans: string; sites: string;
  budgets: number[]; thresholds: number[]; defaults: { budget: number; threshold: number };
  costPerSite: string; people: string; fem?: boolean;
  reached: string; vulnerable: string; costPer: string; uncoveredBefore: string; uncoveredAfter: string;
}

export const CONFIG = {
  // Data copied into public/data/ by scripts/sync-data.mjs before `dev` and `build`.
  dataBase: "/data/handoff/",
  layersBase: "/data/layers/",
  tablesBase: "/data/tables/",
  mapsBase: "/data/maps/",

  // Taha's backend (api/, docker compose). Used automatically when /health answers;
  // otherwise the dashboard reads the handoff files. Port 5173 is in the API CORS list.
  api: { enabled: true, base: "http://localhost:8000/api/v1", timeoutMs: 1500 },
  // Local RAG assistant (api/rag_main.py). Frontend-only integration; no RAG changes.
  assistant: {
    base: process.env.NEXT_PUBLIC_ASSISTANT_API_URL ?? "http://localhost:8001/api/v1",
    healthTimeoutMs: 4000,
  },
  expectedSchemaMajor: 1, // contract 1.6.0: EARI, school EARI, nullable geometry, unlocated tier

  thresholdMin: 60,

  view: { center: [-5.0, 35.3] as [number, number], zoom: 8.35, pitch: 48, bearing: 0 },

  basemap: {
    satellite: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    satelliteAttribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    terrain: "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    terrainAttribution: "Terrain: Mapzen / AWS Terrain Tiles",
    exaggeration: 1.6,
  },

  // Display levels, read from the EARI (the team's priority index) so labels, colours and ranks agree.
  // Very isolated = EARI ≥ 50; isolated = rest of the EARI top 20 %; to watch = EARI ≥ 20.
  // Falls back to the old score when a douar has no EARI. Product choice, not part of the contract.
  levels: [
    { id: "very", label: "Très isolé", color: "#c81e32", test: (v: Village) => (v.eari ?? v.isolation_score_winter ?? 0) >= 50 },
    { id: "iso", label: "Isolé", color: "#e8692e", test: (v: Village) => (v.eari != null ? v.eari_top20 === 1 : v.isolated_flag_winter === 1) },
    { id: "watch", label: "À surveiller", color: "#f0b429", test: (v: Village) => (v.eari ?? v.isolation_score_winter ?? 0) >= 20 },
    { id: "ok", label: "Accessible", color: "#2ea078", test: () => true },
  ] as Level[],

  indicators: {
    // EARI is the team's priority/display index (decision D-026); the old score stays as the reference.
    eari: { label: "Indice EARI (priorité)", field: "eari", unit: "/100", stops: [0, 20, 40, 70], winterOnly: true },
    // Contract 1.6.0 (D-028): school EARI from the official MENPS primary schools of each province.
    school_eari: { label: "Indice EARI école", field: "school_eari", unit: "/100", stops: [0, 20, 40, 70], winterOnly: true },
    score: { label: "Ancien score d'isolement (référence)", field: "isolation_score_winter", unit: "/100", stops: [0, 15, 40, 70], winterOnly: true },
    health: { label: "Temps au centre de santé", field: { winter: "time_health_winter_min", summer: "time_health_summer_min", severe: "time_health_severe_min" }, unit: "min", stops: [0, 30, 60, 120] },
    hospital: { label: "Temps à l'hôpital", field: { winter: "time_hospital_winter_min", summer: "time_hospital_summer_min", severe: "time_hospital_severe_min" }, unit: "min", stops: [0, 60, 120, 240] },
    school: { label: "Temps à l'école primaire", field: { winter: "time_primary_school_winter_min", summer: "time_primary_school_summer_min", severe: "time_primary_school_severe_min" }, unit: "min", stops: [0, 30, 60, 120] },
    road: { label: "Marche jusqu'à la route", field: { winter: "time_road_winter_min", summer: "time_road_summer_min", severe: "time_road_severe_min" }, unit: "min", stops: [0, 15, 45, 120] },
  } as Record<IndicatorKey, Indicator>,
  rampColors: ["#2ea078", "#f0b429", "#e8692e", "#c81e32"],

  // The access-time raster is a Chefchaouen pilot layer; it stays off by default
  // because the rest of the dashboard now covers all eight TTH provinces.
  layers: { access: false, communes: true, health: true, hospital: true, schools: false, park: false, forest: false, rivers: false, flood: false },
  // Stage 05c constraint layers, loaded on first use. Protected areas and the 100-year flood zone exclude sites (D-027).
  constraintLayers: {
    park: { label: "Parc national Talassemtane", file: "constraints_protected_areas.geojson", color: "#15803d", source: "OSM" },
    forest: { label: "Forêts", file: "constraints_forest.geojson", color: "#65a30d", source: "OSM (pas le cadastre forestier)" },
    rivers: { label: "Rivières", file: "constraints_rivers.geojson", color: "#0ea5e9", source: "OSM" },
    flood: { label: "Zones inondables", file: "flood_zones.png", color: "#2563eb", source: "JRC, crues de 100 et 500 ans" },
  } as Record<"park" | "forest" | "rivers" | "flood", { label: string; file: string; color: string; source: string }>,
  facilityTypes: {
    health_centre: { label: "Centre de santé", color: "#1f6feb", group: "health" },
    hospital: { label: "Hôpital", color: "#1e3a8a", group: "hospital" },
    primary_school: { label: "École primaire", color: "#a855f7", group: "schools" },
    college: { label: "Collège", color: "#7c3aed", group: "schools" },
  } as Record<string, { label: string; color: string; group: "health" | "hospital" | "schools" }>,

  scenarios: {
    health: {
      label: "centres de santé", one: "centre de santé", plans: "r2_plans.csv", sites: "r2_sites.csv",
      budgets: [4e6, 8e6, 12e6], thresholds: [60, 90, 120], defaults: { budget: 8e6, threshold: 60 },
      costPerSite: "4 M MAD par centre (capital seul)", people: "personnes", fem: true,
      reached: "people_reached", vulnerable: "most_vulnerable_newly_covered", costPer: "cost_per_person_mad",
      uncoveredBefore: "uncovered_pop_before", uncoveredAfter: "uncovered_pop_after",
    },
    school: {
      label: "écoles primaires", one: "école", plans: "school_plans.csv", sites: "school_sites.csv",
      budgets: [2e6, 4e6, 6e6], thresholds: [15, 30, 45], defaults: { budget: 4e6, threshold: 30 },
      costPerSite: "2 M MAD par école", people: "enfants (7–12 ans)",
      reached: "children_reached", vulnerable: "vulnerable_children_newly_covered", costPer: "cost_per_child_mad",
      uncoveredBefore: "uncovered_children_before", uncoveredAfter: "uncovered_children_after",
    },
  } as Record<ScenType, ScenarioConfig>,
  objectives: {
    efficient: { label: "Efficace", hint: "Couvrir le plus de monde" },
    balanced: { label: "Équilibré", hint: "Compromis" },
    equity_first: { label: "Équité d'abord", hint: "Les plus vulnérables d'abord" },
  } as Record<Objective, { label: string; hint: string }>,

  // Copied from config/parameters.yml; overridden by /methodology when the API is up.
  method: {
    weights: { health_centre: 0.3, hospital: 0.25, road: 0.15, primary_school: 0.15, college: 0.15 } as Record<string, number>,
    thresholds: { health_centre: 60, hospital: 120, road: 30, primary_school: 30, college: 60 } as Record<string, number>,
    labels: { health_centre: "Centre de santé", hospital: "Hôpital", road: "Route goudronnée (à pied)", primary_school: "École primaire", college: "Collège" } as Record<string, string>,
  },

  confidenceLabels: { high: "Haute", medium: "Moyenne", unlocated: "Sans coordonnées", low: "Faible (ancien)" } as Record<string, string>,
};

export type Config = typeof CONFIG;
