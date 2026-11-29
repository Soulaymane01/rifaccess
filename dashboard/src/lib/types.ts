// Shapes of the handoff contract (output/handoff/README.md, schema 1.x) as used by the dashboard.
// Rows are parsed from CSV, so every column may be null; extra columns are allowed.

/** "unlocated" (team rule since 2026-11-28, zero synthetic fallback): no coordinates, no travel times. "low" kept for older data. */
export type Confidence = "high" | "medium" | "low" | "unlocated";

export interface Level {
  id: "very" | "iso" | "watch" | "ok" | "na";
  label: string;
  color: string;
  test: (v: Village) => boolean;
}

export interface Village {
  douar_code: string;
  douar_name_ar: string;
  commune_code: string;
  commune_name_fr: string;
  province?: string;
  lat: number;
  lon: number;
  geolocation_confidence: Confidence;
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
  eari_top20?: number | null;
  equity_intersection?: number | null;
  service_bundle?: number | null;
  access_deficit?: number | null;
  seasonal_penalty?: number | null;
  capacity_gap?: number | null;
  abi_total?: number | null;
  abi_per_capita?: number | null;
  prediction_source?: string | null;
  // Contract 1.4.0 (D-028): school EARI from the 151 official MENPS schools.
  school_eari?: number | null;
  school_eari_rank?: number | null;
  school_eari_top20?: number | null;
  school_equity_intersection?: number | null;
  school_access_deficit?: number | null;
  school_seasonal_penalty?: number | null;
  nearest_primary_school_id?: string | null;
  nearest_primary_school_name?: string | null;
  // Contract 1.5.0 (D-028): school demand = HCP 7–12 cohort allocated to the douar.
  primary_age_population?: number | null;
  primary_age_share?: number | null;
  primary_enrollment_pct?: number | null;
  // travel times: time_<service>_<season>_min (winter from the contract; summer/severe from Stage 05 when consistent)
  [key: string]: unknown;
  level: Level;
  regional?: boolean;
}

export interface Commune {
  commune_code: string;
  commune_name_fr: string;
  douars: number;
  population: number;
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
  school_equity_intersection_children?: number | null;
  primary_age_population?: number | null;
  mean_primary_enrollment_pct?: number | null;
  equity_intersection_douars?: number | null;
  equity_intersection_population?: number | null;
  r1_priority_rank: number;
}

export type Row = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

export interface Plan extends Row {
  plan_id: string;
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
  site_id: string;
  commune_code: string;
  commune_name_fr: string;
  lon: number;
  lat: number;
  cost_mad: number;
}

/** One of the 523 feasible sites (Stage 09) with its screening flags and eligibility (dashboard/data/candidate_sites.csv). */
export interface Candidate extends Row {
  site_id: string;
  commune_code: string;
  commune_name_fr: string;
  lon: number;
  lat: number;
  near_existing_health: number;     // within 1 km of an existing health centre (pipelines/09_sites.py)
  near_existing_school: number;     // within 1 km of an existing primary school (pipelines/14_school_siting.py)
  eligible_for_r2: number;          // not in a protected area nor in the JRC 100-year flood zone (D-027)
  health_candidate: number;         // eligible and new: the sites pipeline 11 gives to the solver
  school_candidate: number;         // eligible and new: the sites pipeline 14 gives to the solver
  health_plans: number;             // number of team plans (handoff) that select this site
  school_plans: number;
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
  communes: Commune[];
  communeGeo: FeatureCollection | null;
  facilities: FeatureCollection | null;
  access: AccessOverlay | null;
  severeSummary: SevereSummary | null;
  legs: Map<string, Row>;
  siteConstraints: Map<string, Row>;   // Stage 05c screening flags per candidate site (Mohamed)
  candidates: Candidate[];             // all 523 feasible sites with eligibility (empty if candidate_sites.csv is missing)
  candById: Map<string, Candidate>;
  reach: Map<string, Array<[string, number]>> | null;  // site_id → [douar_code, winter minutes] within 120 min (Stage 05b)
  methodology: Row | null;
  byCode: Map<string, Village>;
  communeByCode: Map<string, Commune>;
  warning?: string;
}

export interface ScenData { plans: Plan[]; sites: Site[]; source: "api" | "files" }
