// RifAccess dashboard — configuration.
// Everything that is a product choice (not data) lives here, so the team can
// change it without touching app.js.

window.RIFACCESS_CONFIG = {
  // Handoff folder. Relative to dashboard/index.html when the repo root is
  // served with `make dashboard` (default: http://localhost:5175).
  // Ports 5173 and 5175 are in the API CORS allow-list; the API uses 8000.
  // If the API is not reachable, the page falls back to output/handoff/.
  dataBase: "../output/handoff/",
  // Taha's backend (api/, docker compose). Used automatically when /health answers;
  // otherwise the page reads output/handoff/ directly. Ports 5173/5175 are in its CORS list.
  api: { enabled: true, base: "http://localhost:8000/api/v1", timeoutMs: 1500 },
  expectedSchemaMajor: 1, // contract 1.x (1.3.0 adds EARI/equity fields; additive)

  // Policy threshold (manifest.headline.r2_binding_threshold_min).
  thresholdMin: 60,

  // Initial map view: Chefchaouen pilot.
  view: { center: [-5.02, 35.10], zoom: 9.2, pitch: 55, bearing: -12 },

  // Free basemaps, no API key.
  basemap: {
    satellite: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    satelliteAttribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    terrain: "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
    terrainAttribution: "Terrain: Mapzen / AWS Terrain Tiles",
    exaggeration: 1.6,
  },

  // Display levels. ⚠ Product choice, to validate with Soulaymane:
  // "isolated" = isolated_flag_winter (health centre > 60 min in winter),
  // split by isolation_score_winter. Not part of the handoff contract.
  levels: [
    { id: "very", label: "Très isolé", color: "#c81e32", test: v => v.isolated_flag_winter === 1 && v.isolation_score_winter >= 50 },
    { id: "iso", label: "Isolé", color: "#e8692e", test: v => v.isolated_flag_winter === 1 },
    { id: "watch", label: "À surveiller", color: "#f0b429", test: v => v.isolation_score_winter >= 15 },
    { id: "ok", label: "Accessible", color: "#2ea078", test: () => true },
  ],

  // Indicators the map can colour by.
  indicators: {
    eari: { label: "Indice EARI (priorité)", field: "eari", unit: "/100", stops: [0, 20, 40, 70], winterOnly: true },
    score: { label: "Ancien score d'isolement (référence)", field: "isolation_score_winter", unit: "/100", stops: [0, 15, 40, 70], winterOnly: true },
    health: { label: "Temps au centre de santé", field: { winter: "time_health_winter_min", summer: "time_health_summer_min", severe: "time_health_severe_min" }, unit: "min", stops: [0, 30, 60, 120] },
    hospital: { label: "Temps à l'hôpital", field: { winter: "time_hospital_winter_min", summer: "time_hospital_summer_min", severe: "time_hospital_severe_min" }, unit: "min", stops: [0, 60, 120, 240] },
    school: { label: "Temps à l'école primaire", field: { winter: "time_primary_school_winter_min", summer: "time_primary_school_summer_min", severe: "time_primary_school_severe_min" }, unit: "min", stops: [0, 30, 60, 120] },
    road: { label: "Marche jusqu'à la route", field: { winter: "time_road_winter_min", summer: "time_road_summer_min", severe: "time_road_severe_min" }, unit: "min", stops: [0, 15, 45, 120] },
  },
  rampColors: ["#2ea078", "#f0b429", "#e8692e", "#c81e32"],

  // Extra map layers (dashboard/data/, built from data/interim/ of the geo pipeline).
  layersBase: "data/",
  layers: { access: true, communes: true, health: true, schools: false },
  facilityTypes: {
    health_centre: { label: "Centre de santé", color: "#1f6feb", group: "health", r: 6 },
    hospital: { label: "Hôpital", color: "#1e3a8a", group: "health", r: 8 },
    primary_school: { label: "École primaire", color: "#a855f7", group: "schools", r: 4.5 },
    college: { label: "Collège", color: "#7c3aed", group: "schools", r: 5.5 },
  },

  // Scenarios (R2). Field names follow output/handoff/README.md (schema 1.3.0).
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
      costPerSite: "2 M MAD par école", people: "enfants (moins de 15 ans)",
      reached: "children_reached", vulnerable: "vulnerable_children_newly_covered", costPer: "cost_per_child_mad",
      uncoveredBefore: "uncovered_children_before", uncoveredAfter: "uncovered_children_after",
    },
  },
  objectives: {
    efficient: { label: "Efficace", hint: "Couvrir le plus de monde" },
    balanced: { label: "Équilibré", hint: "Compromis" },
    equity_first: { label: "Équité d'abord", hint: "Les plus vulnérables d'abord" },
  },

  // Méthode page. Copied from config/parameters.yml (isolation weights and thresholds).
  tablesBase: "../output/tables/",
  method: {
    weights: { health_centre: 0.30, hospital: 0.25, road: 0.15, primary_school: 0.15, college: 0.15 },
    thresholds: { health_centre: 60, hospital: 120, road: 30, primary_school: 30, college: 60 },
    labels: { health_centre: "Centre de santé", hospital: "Hôpital", road: "Route goudronnée (à pied)", primary_school: "École primaire", college: "Collège" },
  },

  confidenceLabels: { high: "Haute", medium: "Moyenne", unlocated: "Sans coordonnées", low: "Faible" },
};
