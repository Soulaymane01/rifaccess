import { CONFIG, type Season } from "./config";

export const fmt = (n: unknown, d = 0): string =>
  n == null || Number.isNaN(Number(n)) ? "–" : Number(n).toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: d });

export const fmtMAD = (n: number | null | undefined): string =>
  n == null ? "–" : n >= 1e6 ? `${fmt(n / 1e6, n % 1e6 ? 1 : 0)} M MAD` : `${fmt(n)} MAD`;

export const norm = (s: unknown): string =>
  String(s ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

export const sum = (xs: Array<number | null | undefined>): number => xs.reduce<number>((s, x) => s + (x || 0), 0);

/** Access burden in person-hours per year, written short (≈ 6,7 M h / ≈ 120 000 h). */
export const fmtHours = (h: number): string => {
  if (h >= 1e6) return `≈ ${fmt(h / 1e6, 1)} M h`;
  if (h >= 1e4) return `≈ ${fmt(Math.round(h / 1e3) * 1e3)} h`;
  return `≈ ${fmt(Math.round(h / 100) * 100)} h`;
};

export const SEASON_NAME: Record<Season, string> = { summer: "été", winter: "hiver", severe: "neige forte" };
export const SEASON_ICON: Record<Season, string> = { summer: "☀", winter: "❄", severe: "❄❄" };
export const CONF_COLOR: Record<string, string> = { high: "#16a34a", medium: "#d97706", unlocated: "#dc2626", low: "#dc2626" };

const REASONS: Array<[RegExp, (m: RegExpMatchArray) => string]> = [
  [/^walk_to_paved_road_(\d+)_min$/, (m) => `Route goudronnée à ${m[1]} min à pied`],
  [/^health_centre_over_threshold_by_(\d+)_min$/, (m) => `Centre de santé : ${m[1]} min au-delà du seuil de ${CONFIG.thresholdMin} min`],
  [/^primary_school_(\d+)_min$/, (m) => `École primaire à ${m[1]} min`],
  [/^college_(\d+)_min$/, (m) => `Collège à ${m[1]} min`],
  [/^hospital_(\d+)_min$/, (m) => `Hôpital à ${m[1]} min`],
  [/^no_paved_road_within_([\d.]+)_km$/, (m) => `Aucune route goudronnée à moins de ${m[1].replace(".", ",")} km`],
  [/^within_all_thresholds$/, () => "Tous les services sont dans les seuils"],
];

/** Translate the pipeline's semicolon-separated reason codes into French sentences. */
export function reasons(codes: string | null | undefined): string[] {
  if (!codes) return [];
  return codes.split(";").map((s) => s.trim()).filter(Boolean).map((code) => {
    for (const [re, f] of REASONS) { const m = code.match(re); if (m) return f(m); }
    return code.replace(/_/g, " ");
  });
}

export const reasonCodes = (codes: string | null | undefined): string[] =>
  (codes || "").split(";").map((s) => s.trim()).filter(Boolean);
