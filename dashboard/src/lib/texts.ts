// Fixed wording shared by the brief and the method page (display rules of the handoff contract).
export const CAVEATS = [
  "Validation sur données uniquement : pas de visite terrain ni d'entretiens.",
  "Temps de trajet calculés par SIG (marche + route, hiver modéré) ; les douars à géolocalisation peu fiable ne suffisent pas pour décider.",
  "Non pris en compte : personnel, équipement, foncier. Contraintes de terrain vérifiées sur carte seulement.",
  "Les sites proposés sont des options sous un scénario donné, pas une recommandation fixe.",
];

export const ASSUMPTIONS = [
  "Coût : 4 M MAD par centre de santé, 2 M MAD par école (investissement seul, hypothèses).",
  "Seuil de politique : 60 min en hiver jusqu'au centre de santé.",
  "Un nouveau centre couvre toute la demande sous le seuil (pas de limite de capacité).",
];

// French labels for the M1 features (output/tables/feature_dictionary.csv).
export const FEAT_FR: Record<string, string> = {
  dist_osm_paved_km: "Distance à une route goudronnée (OSM)", dist_osm_carrossable_km: "Distance à une piste carrossable (OSM)",
  cost_winter_mod_spm: "Difficulté de marche en hiver (relief)", cost_winter_sev_spm: "Difficulté de marche par neige forte",
  cost_summer_spm: "Difficulté de marche en été", commune_area_km2: "Superficie de la commune", elevation_m: "Altitude du douar",
  population_15km: "Population à moins de 15 km", population_10km: "Population à moins de 10 km", population_5km: "Population à moins de 5 km",
  dist_paved_road_km: "Distance à la route goudronnée (déclarée HCP)", dist_carrossable_road_km: "Distance à la piste (déclarée HCP)",
  commune_douar_count: "Nombre de douars de la commune", slope_rise_run: "Pente", slope_pct: "Pente (%)",
  dist_commune_centroid_km: "Distance au centre de la commune", commune_population: "Population de la commune",
  share_under_15: "Part des moins de 15 ans", share_60_plus: "Part des 60 ans et plus", pop_15_plus: "Population de 15 ans et plus",
  confidence_score: "Confiance de géolocalisation", households: "Ménages", population: "Population du douar",
  vulnerability_pct: "Vulnérabilité", walk_speed_summer_kmh: "Vitesse de marche en été",
};

export const GROUP_FR: Record<string, string> = {
  road_osm: "Routes et pistes (OpenStreetMap)", road_hcp: "Routes (déclarations HCP)", terrain: "Relief et difficulté de marche",
  context: "Contexte (commune, population alentour)", population: "Population du douar", confidence: "Qualité de géolocalisation", geolocation: "Qualité de géolocalisation",
};
