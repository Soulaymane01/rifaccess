// Shapes of the handoff contract (output/handoff/README.md, schema 1.x) as used by the dashboard.
// Rows are parsed from CSV, so every column may be null; extra columns are allowed.

export type Confidence = "high" | "medium" | "unlocated";

/** « Trajet » destination drawn on the map from the douar card. */
export type RouteKind = "hospital" | "health" | "school";

export interface Level {
  id: "very" | "iso" | "watch" | "ok";
  label: string;
  color: string;
  test: (v: Village) => boolean;
}

export interface ProvinceSummary {
  province: string;
  douars: number;
  located: number;
  unlocated: number;
  population: number;
  located_population: number;
  unlocated_population: number;
}

export interface Village {
  douar_code: string;
  douar_name_ar: string;
  commune_code: string;
  commune_name_fr: string;
  province?: string;
  lat: number | null;
  lon: number | null;
  geolocation_confidence: Confidence;
  unlocated?: boolean;
  population: number | null;
  households?: number | null;
  vulnerability_pct?: number | null;
  share_60_plus?: number | null;
  isolation_score_winter: number | null;
  isolated_flag_winter: number | null;
  isolation_rank: number | null;
  reasons_winter?: string | null;
  m1_pred_winter_min?: number | null;
  m1_p10_winter_min?: number | null;
  m1_q90_winter_min?: number | null;
  // Contract 1.3.0 (EARI spike, D-026)
  eari?: number | null;
  eari_rank?: number | null;
  regional_eari_rank?: number | null;
  regional_isolation_rank?: number | null;
  regional_school_eari_rank?: number | null;
  eari_top20?: number | null;
  equity_intersection?: number | null;
  service_bundle?: number | null;
  access_deficit?: number | null;
  seasonal_penalty?: number | null;
  capacity_gap?: number | null;
  abi_total?: number | null;
  abi_per_capita?: number | null;
  prediction_source?: string | null;
  // Contract 1.4.0 (D-028): school EARI from the official MENPS primary schools of each province.
  school_eari?: number | null;
  school_eari_rank?: number | null;
  school_eari_top20?: number | null;
  school_equity_intersection?: number | null;
  school_access_deficit?: number | null;
  school_seasonal_penalty?: number | null;
  nearest_primary_school_id?: string | null;
  nearest_primary_school_name?: string | null;
  // travel times: time_<service>_<season>_min (winter from the contract; summer/severe from Stage 05 when consistent)
  [key: string]: unknown;
  level: Level;
  regional?: boolean;
}

export interface MeasureEstimate {
  distanceKm: number;
  walkMinutes: number;
  seasonFactor: number;
  ascentM: number;
  descentM: number;
  minElevationM: number | null;
  maxElevationM: number | null;
  terrainAvailable: boolean;
  samples: number;
  profile: Array<{ distanceKm: number; elevationM: number | null }>;
}

export interface Commune {
  commune_code: string;
  commune_name_fr: string;
  province?: string;
  douars: number;
  douars_located?: number | null;
  douars_unlocated?: number | null;
  population: number;
  population_located?: number | null;
  population_unlocated?: number | null;
  pct_douars_high_confidence: number | null;
  pct_covered_60_winter: number | null;
  pct_covered_60_summer: number | null;
  population_beyond_60_winter: number | null;
  mean_time_health_winter_min: number | null;
  mean_isolation_score_winter?: number | null;
  mean_eari?: number | null;
  mean_school_eari?: number | null;
  mean_vulnerability_pct?: number | null;
  school_equity_intersection_douars?: number | null;
  school_equity_intersection_population?: number | null;
  equity_intersection_douars?: number | null;
  equity_intersection_population?: number | null;
  r1_priority_rank: number | null;
  regional_priority_rank?: number | null;
}

export type Row = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export interface Plan extends Row {
  plan_id: string;
  base_plan_id?: string;
  province?: string;
  objective: "efficient" | "balanced" | "equity_first";
  budget_mad: number;
  threshold_min: number;
  sites_selected: number;
  selected_site_ids: string;
  selected_communes: string;
  coverage_before_pct: number;
  coverage_after_pct: number;
  coverage_gain_pp: number;
  most_vulnerable_before_pct: number;
  most_vulnerable_after_pct: number;
  mean_time_before_min: number;
  mean_time_after_min: number;
  status?: string;
}

export interface Site extends Row {
  plan_id: string;
  province?: string;
  site_id: string;
  commune_code: string;
  commune_name_fr: string;
  lon: number;
  lat: number;
  cost_mad: number;
}

export interface Manifest {
  schema_version: string;
  generated_at: string;
  headline?: Row;
  assumptions?: string[];
  caveats?: string[];
}

export interface AccessOverlay {
  coordinates: [[number, number], [number, number], [number, number], [number, number]];
  colors: string[];
  stops_min: number[];
}

export interface SevereSummary {
  pop_beyond_60: { summer: number; winter: number; severe: number };
  pop_total: number;
  hospital_beyond_120?: { winter: number; severe: number };
}

export interface FeatureCollection {
  type: "FeatureCollection";
  features: Array<{ type: "Feature"; geometry: any; properties: Row }>; // eslint-disable-line @typescript-eslint/no-explicit-any
}

export interface DataBundle {
  source: "api" | "files";
  apiHealth: Row | null;
  manifest: Manifest;
  villages: Village[];
  region: Village[];
  provinces: ProvinceSummary[];
  communes: Commune[];
  communeGeo: FeatureCollection | null;
  facilities: FeatureCollection | null;
  access: AccessOverlay | null;
  severeSummary: SevereSummary | null;
  legs: Map<string, Row>;
  siteConstraints: Map<string, Row>;   // Stage 05c screening flags per candidate site (Mohamed)
  methodology: Row | null;
  byCode: Map<string, Village>;
  communeByCode: Map<string, Commune>;
  warning?: string;
}

export interface ScenData { plans: Plan[]; sites: Site[]; source: "api" | "files"; province: string }
