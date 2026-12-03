// Terrain-aware travel estimate for the map measuring tool.
//
// The line remains a direct ("as the crow flies") line: there is no routing
// graph in the static dashboard. Time is estimated by sampling the real DEM
// (MapLibre terrain) along that line, applying Tobler's hiking function and a
// season factor calibrated from the dashboard's own walk/service time ratios.
// It is explicitly off-road: not a road itinerary and not field-validated.

import type { Season } from "./config";
import type { DataBundle, MeasureEstimate } from "./types";

export type LngLat = [number, number];

const R = 6371;
const rad = Math.PI / 180;

export function haversineKm(a: LngLat, b: LngLat): number {
  const dLat = (b[1] - a[1]) * rad;
  const dLon = (b[0] - a[0]) * rad;
  const s =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

function median(values: number[], fallback: number): number {
  const clean = values.filter((v) => Number.isFinite(v) && v > 0).sort((a, b) => a - b);
  if (!clean.length) return fallback;
  const mid = Math.floor(clean.length / 2);
  return clean.length % 2 ? clean[mid] : (clean[mid - 1] + clean[mid]) / 2;
}

/** Season multiplier for walking time, calibrated from the current handoff data. */
export function seasonWalkFactor(data: DataBundle, season: Season): number {
  if (season === "summer") return 1;

  if (season === "winter") {
    const ratios: number[] = [];
    for (const village of data.villages) {
      const leg = data.legs.get(String(village.douar_code));
      if (!leg) continue;
      const summer = Number(leg.walk_summer_min);
      const winter = Number(leg.walk_winter_min);
      if (summer > 0 && winter > 0) ratios.push(winter / summer);
    }
    // The TTH walk legs give ~1.50 in the current contract.
    return median(ratios, 1.5);
  }

  // Heavy snow has no separate walking leg in the handoff. Use the median
  // seasonal amplification of the available health/school/college/road times.
  const ratios: number[] = [];
  const pairs: Array<[string, string]> = [
    ["time_health_summer_min", "time_health_severe_min"],
    ["time_primary_school_summer_min", "time_primary_school_severe_min"],
    ["time_college_summer_min", "time_college_severe_min"],
    ["time_road_summer_min", "time_road_severe_min"],
  ];
  for (const village of data.villages) {
    for (const [summerKey, severeKey] of pairs) {
      const summer = Number(village[summerKey]);
      const severe = Number(village[severeKey]);
      if (summer > 0 && severe > 0) ratios.push(severe / summer);
    }
  }
  return median(ratios, 1.7);
}

/**
 * Sample a direct line, apply Tobler's hiking speed to each segment, and add
 * cumulative ascent/descent. Missing DEM samples are handled as flat segments
 * and surfaced via ``terrainAvailable``.
 */
export function buildMeasureEstimate(
  points: LngLat[],
  elevationAt: (point: LngLat) => number | null,
  season: Season,
  data: DataBundle,
): MeasureEstimate | null {
  if (points.length !== 2) return null;

  const [a, b] = points;
  const direct = haversineKm(a, b);
  if (!Number.isFinite(direct) || direct <= 0) return null;

  const sampleCount = Math.max(12, Math.min(80, Math.ceil(direct / 0.25) + 1));
  const profile: MeasureEstimate["profile"] = [];
  for (let i = 0; i < sampleCount; i++) {
    const t = i / (sampleCount - 1);
    const p: LngLat = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
    profile.push({
      distanceKm: direct * t,
      elevationM: elevationAt(p),
    });
  }

  const validElevations = profile
    .map((p) => p.elevationM)
    .filter((e): e is number => e != null && Number.isFinite(e));
  const terrainAvailable = validElevations.length >= Math.max(3, Math.ceil(sampleCount * 0.5));

  let walkMinutes = 0;
  let ascentM = 0;
  let descentM = 0;
  for (let i = 1; i < profile.length; i++) {
    const prev = profile[i - 1];
    const cur = profile[i];
    const segmentKm = Math.max(0, cur.distanceKm - prev.distanceKm);
    const e0 = prev.elevationM;
    const e1 = cur.elevationM;
    const slope = e0 != null && e1 != null && segmentKm > 0
      ? (e1 - e0) / (segmentKm * 1000)
      : 0;
    // Tobler's hiking function: 6 km/h at the optimal -5% slope.
    const speedKmh = 6 * Math.exp(-3.5 * Math.abs(slope + 0.05));
    walkMinutes += (segmentKm / Math.max(0.8, speedKmh)) * 60;
    if (e0 != null && e1 != null) {
      if (e1 > e0) ascentM += e1 - e0;
      else descentM += e0 - e1;
    }
  }

  const factor = seasonWalkFactor(data, season);
  const minElevationM = validElevations.length ? Math.min(...validElevations) : null;
  const maxElevationM = validElevations.length ? Math.max(...validElevations) : null;

  return {
    distanceKm: direct,
    walkMinutes: walkMinutes * factor,
    seasonFactor: factor,
    ascentM,
    descentM,
    minElevationM,
    maxElevationM,
    terrainAvailable,
    samples: sampleCount,
    profile,
  };
}
